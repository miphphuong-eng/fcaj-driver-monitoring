from __future__ import annotations

import csv
import math
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any


# The first 12 columns are required by src/analysis/temporal_analysis.py.
CSV_FIELDS = [
    "frame_index", "timestamp_ms", "face_valid", "pose_valid", "calibrated",
    "ear_left", "ear_right", "ear", "mar",
    "pitch_deg", "yaw_deg", "roll_deg",
    "left_eye_class", "left_eye_class_id",
    "left_open_prob", "left_half_open_prob", "left_closed_prob",
    "right_eye_class", "right_eye_class_id",
    "right_open_prob", "right_half_open_prob", "right_closed_prob",
    "face_count", "left_roi_status", "right_roi_status",
    "mediapipe_ms", "feature_extraction_ms", "mobilenet_ms",
    "head_pose_ms", "total_ms",
    "source_frame_index", "source_timestamp_ms", "source_fps", "driver_state",
]


class FeatureLoggerService:
    """Thread-safe CSV session logger for FCAJ frame inference results."""

    def __init__(self, output_dir: str | Path = "data/features") -> None:
        self.output_dir = Path(output_dir)
        self._lock = threading.RLock()
        self._active = False
        self._session_id = None
        self._output_file = None
        self._file_handle = None
        self._writer = None
        self._started_ns = None
        self._last_timestamp_ms = -1.0
        self._frame_index = 0
        self._frames_logged = 0
        self._last_session_file = None

    @staticmethod
    def _clean_value(value: Any) -> Any:
        if value is None:
            return ""
        if hasattr(value, "item"):
            try:
                value = value.item()
            except Exception:
                pass
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, float) and not math.isfinite(value):
            return ""
        return value

    def start_session(self) -> dict:
        with self._lock:
            if self._active:
                raise RuntimeError(
                    "A feature-logging session is already active. "
                    "Stop it before starting another."
                )

            self.output_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
            self._session_id = f"{stamp}_{uuid.uuid4().hex[:6]}"
            self._output_file = self.output_dir / f"features_{self._session_id}.csv"

            self._file_handle = self._output_file.open(
                "w", newline="", encoding="utf-8"
            )
            self._writer = csv.DictWriter(
                self._file_handle,
                fieldnames=CSV_FIELDS,
                extrasaction="ignore",
            )
            self._writer.writeheader()
            self._file_handle.flush()

            self._started_ns = time.perf_counter_ns()
            self._last_timestamp_ms = -1.0
            self._frame_index = 0
            self._frames_logged = 0
            self._active = True
            return self.get_status()

    def append_frame(self, payload: dict[str, Any]) -> dict:
        with self._lock:
            if not self._active or self._writer is None or self._started_ns is None:
                return {
                    "active": False,
                    "logged": False,
                    "message": "Feature logging is not active.",
                }

            # Normal image/frame logging uses elapsed wall-clock time.
            # Video logging may provide the original media timestamp so that
            # temporal analysis follows the source video timeline.
            elapsed = (time.perf_counter_ns() - self._started_ns) / 1_000_000
            supplied_timestamp = payload.get("timestamp_ms")
            try:
                timestamp_ms = (
                    float(supplied_timestamp)
                    if supplied_timestamp is not None
                    else elapsed
                )
            except (TypeError, ValueError):
                timestamp_ms = elapsed

            if not math.isfinite(timestamp_ms):
                timestamp_ms = elapsed

            timestamp_ms = round(timestamp_ms, 3)

            # temporal_analysis.py requires strictly increasing timestamps.
            if timestamp_ms <= self._last_timestamp_ms:
                timestamp_ms = round(self._last_timestamp_ms + 0.001, 3)

            row = {name: "" for name in CSV_FIELDS}
            row["frame_index"] = self._frame_index
            row["timestamp_ms"] = timestamp_ms
            for key, value in payload.items():
                if key in row and key not in {"frame_index", "timestamp_ms"}:
                    row[key] = self._clean_value(value)

            self._writer.writerow(row)
            self._file_handle.flush()

            logged_index = self._frame_index
            self._frame_index += 1
            self._frames_logged += 1
            self._last_timestamp_ms = timestamp_ms

            return {
                "active": True,
                "logged": True,
                "session_id": self._session_id,
                "frame_index": logged_index,
                "timestamp_ms": timestamp_ms,
                "frames_logged": self._frames_logged,
            }

    def stop_session(self) -> dict:
        with self._lock:
            if self._file_handle is not None:
                try:
                    self._file_handle.flush()
                    self._file_handle.close()
                finally:
                    self._file_handle = None
                    self._writer = None

            self._active = False
            if self._output_file is not None:
                self._last_session_file = str(self._output_file.resolve())
            return self.get_status()

    def get_status(self) -> dict:
        with self._lock:
            output_file = (
                str(self._output_file.resolve())
                if self._output_file is not None
                else self._last_session_file
            )
            return {
                "active": self._active,
                "session_id": self._session_id,
                "frames_logged": self._frames_logged,
                "output_file": output_file,
                "output_directory": str(self.output_dir.resolve()),
                "required_temporal_analysis_columns": [
                    "frame_index", "timestamp_ms", "face_valid", "pose_valid",
                    "calibrated", "ear_left", "ear_right", "ear", "mar",
                    "pitch_deg", "yaw_deg", "roll_deg",
                ],
            }

    def close(self) -> None:
        """Close an active CSV safely during application shutdown."""
        self.stop_session()
