import json
import threading
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np


class HeadPoseService:
    """
    Head-pose estimation with persistent neutral-pose calibration.

    The neutral rotation is saved to:
        <project_root>/data/calibration/head_pose.json

    A completed calibration is automatically loaded on the next backend
    startup. Recalibration replaces the saved calibration only after the
    requested number of valid frames has been collected successfully.
    """

    def __init__(self, calibration_frames=25, calibration_path=None):
        self.calibration_frames = int(calibration_frames)
        if self.calibration_frames < 1:
            raise ValueError("calibration_frames must be at least 1")

        project_root = Path(__file__).resolve().parents[3]
        self.calibration_path = (
            Path(calibration_path)
            if calibration_path is not None
            else project_root / "data" / "calibration" / "head_pose.json"
        )

        self.neutral_rotation = None
        self.calibration_samples = []
        self.calibrating = False

        self.persistence_loaded = False
        self.persistence_error = None
        self.last_saved_at = None

        self._lock = threading.RLock()

        # Restore the last successfully saved neutral pose on startup.
        self._load_calibration()

    def get_rotation(self, matrix):
        if matrix is None:
            return None

        try:
            matrix = np.asarray(matrix, dtype=np.float64)
        except (TypeError, ValueError):
            return None

        if matrix.size != 16:
            return None

        matrix = matrix.reshape(4, 4)
        basis = matrix[:3, :3]

        if not np.isfinite(basis).all():
            return None

        # Project the upper-left 3x3 block onto the nearest valid
        # rotation matrix, preserving the original implementation.
        u, _, vt = np.linalg.svd(basis)
        correction = np.diag([
            1.0,
            1.0,
            np.linalg.det(u @ vt)
        ])

        rotation = u @ correction @ vt
        if not np.isfinite(rotation).all():
            return None

        return rotation

    @staticmethod
    def mean_rotation(rotations):
        if rotations is None or len(rotations) == 0:
            return None

        u, _, vt = np.linalg.svd(np.sum(rotations, axis=0))
        correction = np.diag([
            1.0,
            1.0,
            np.linalg.det(u @ vt)
        ])

        return u @ correction @ vt

    @staticmethod
    def _is_valid_rotation(rotation):
        try:
            rotation = np.asarray(rotation, dtype=np.float64)
        except (TypeError, ValueError):
            return False

        if rotation.shape != (3, 3) or not np.isfinite(rotation).all():
            return False

        identity = np.eye(3, dtype=np.float64)
        orthogonality_error = np.linalg.norm(
            rotation.T @ rotation - identity,
            ord="fro"
        )
        determinant = float(np.linalg.det(rotation))

        return (
            orthogonality_error <= 1e-2
            and 0.98 <= determinant <= 1.02
        )

    def _load_calibration(self):
        with self._lock:
            if not self.calibration_path.is_file():
                self.persistence_loaded = False
                return False

            try:
                with self.calibration_path.open("r", encoding="utf-8") as f:
                    payload = json.load(f)

                rotation = np.asarray(
                    payload.get("neutral_rotation"),
                    dtype=np.float64
                )

                if not self._is_valid_rotation(rotation):
                    raise ValueError(
                        "Saved neutral_rotation is not a valid 3x3 rotation matrix."
                    )

                self.neutral_rotation = rotation
                self.persistence_loaded = True
                self.persistence_error = None
                self.last_saved_at = payload.get("saved_at")
                return True

            except Exception as exc:
                # Do not silently use malformed calibration data.
                self.neutral_rotation = None
                self.persistence_loaded = False
                self.persistence_error = (
                    f"Could not load calibration: {exc}"
                )
                return False

    def _save_calibration(self, rotation):
        if not self._is_valid_rotation(rotation):
            self.persistence_error = "Refusing to save an invalid rotation matrix."
            return False

        saved_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "schema_version": 1,
            "name": "FCAJ Head Pose Neutral Calibration",
            "saved_at": saved_at,
            "calibration_frames": self.calibration_frames,
            "neutral_rotation": np.asarray(
                rotation, dtype=np.float64
            ).tolist()
        }

        temp_path = self.calibration_path.with_name(
            self.calibration_path.name + ".tmp"
        )

        try:
            self.calibration_path.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            with temp_path.open("w", encoding="utf-8", newline="\n") as f:
                json.dump(payload, f, indent=2)
                f.write("\n")
                f.flush()

            # Atomic replacement prevents a partially written JSON file.
            temp_path.replace(self.calibration_path)

            self.persistence_loaded = True
            self.persistence_error = None
            self.last_saved_at = saved_at
            return True

        except Exception as exc:
            self.persistence_error = f"Could not save calibration: {exc}"
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
            return False

    def relative_angles(self, rotation):
        relative = rotation @ self.neutral_rotation.T
        angles = cv2.RQDecomp3x3(relative)[0]
        pitch, yaw, roll = angles
        return float(pitch), float(yaw), float(roll)

    def start_calibration(self):
        with self._lock:
            # Keep the old saved calibration active until the new one
            # has collected all required valid frames successfully.
            self.calibration_samples.clear()
            self.calibrating = True
            return self.get_status()

    def reset_calibration(self):
        with self._lock:
            self.calibration_samples.clear()
            self.neutral_rotation = None
            self.calibrating = False
            self.persistence_loaded = False
            self.last_saved_at = None
            self.persistence_error = None

            try:
                if self.calibration_path.exists():
                    self.calibration_path.unlink()
            except OSError as exc:
                self.persistence_error = (
                    f"Calibration reset in memory, but saved file could not "
                    f"be deleted: {exc}"
                )

            return self.get_status()

    def preview(self, matrix):
        """Use the live calibration as a reference without collecting samples."""
        return self.process(matrix, collect_calibration=False)

    def process(self, matrix, *, collect_calibration=True):
        with self._lock:
            rotation = self.get_rotation(matrix)

            if rotation is None:
                return {
                    "status": "pose_matrix_unavailable",
                    "calibrated": self.neutral_rotation is not None,
                    "pose_valid": False,
                    "pitch_deg": None,
                    "yaw_deg": None,
                    "roll_deg": None,
                    "calibration": {
                        "active": self.calibrating,
                        "samples_collected": len(self.calibration_samples),
                        "required_frames": self.calibration_frames
                    }
                }

            if self.calibrating and collect_calibration:
                self.calibration_samples.append(rotation)
                collected = len(self.calibration_samples)

                if collected >= self.calibration_frames:
                    new_neutral = self.mean_rotation(
                        self.calibration_samples
                    )

                    if new_neutral is None or not self._is_valid_rotation(new_neutral):
                        self.calibration_samples.clear()
                        self.calibrating = False
                        return self._response(
                            "calibration_failed",
                            False
                        )

                    # Commit the new calibration in memory, then persist it.
                    self.neutral_rotation = new_neutral
                    self.calibration_samples.clear()
                    self.calibrating = False
                    saved = self._save_calibration(new_neutral)

                    result = self._response(
                        "calibration_complete",
                        False
                    )
                    result["calibration_persisted"] = saved
                    if self.persistence_error:
                        result["persistence_error"] = self.persistence_error
                    return result

                return self._response("calibrating", False)

            if self.neutral_rotation is None:
                return self._response("not_calibrated", False)

            pitch, yaw, roll = self.relative_angles(rotation)

            result = self._response("tracking", True)
            result.update({
                "pitch_deg": round(pitch, 4),
                "yaw_deg": round(yaw, 4),
                "roll_deg": round(roll, 4)
            })
            return result

    def _response(self, status, pose_valid):
        return {
            "status": status,
            "calibrated": self.neutral_rotation is not None,
            "pose_valid": pose_valid,
            "pitch_deg": None,
            "yaw_deg": None,
            "roll_deg": None,
            "calibration": {
                "active": self.calibrating,
                "samples_collected": len(self.calibration_samples),
                "required_frames": self.calibration_frames
            }
        }

    def get_status(self):
        with self._lock:
            return {
                "name": "Head Pose Estimation",
                "available": True,
                "calibrated": self.neutral_rotation is not None,
                "calibrating": self.calibrating,
                "calibration_frames": self.calibration_frames,
                "samples_collected": len(self.calibration_samples),
                "persistence": {
                    "enabled": True,
                    "loaded": self.persistence_loaded,
                    "file": str(self.calibration_path),
                    "last_saved_at": self.last_saved_at,
                    "error": self.persistence_error
                }
            }
