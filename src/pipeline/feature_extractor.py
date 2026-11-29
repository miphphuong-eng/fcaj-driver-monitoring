"""FCAJ: real-time EAR + MAR + calibrated head-pose feature extraction.

Place at src/pipeline/feature_extractor.py inside driver-monitoring-fcaj.
Run: python src/pipeline/feature_extractor.py
Keys: C = calibrate neutral pose, R = reset calibration, Q = quit.
CSV is saved locally to data/features/ (no video is recorded).
"""

import csv
import time
from datetime import datetime
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = PROJECT_ROOT / "models" / "mediapipe" / "face_landmarker.task"
OUTPUT_DIR = PROJECT_ROOT / "data" / "features"
CAMERA_INDEX = 0
WIDTH, HEIGHT = 640, 480
CALIBRATION_FRAMES = 25

# Order: outer corner, upper1, upper2, inner corner, lower2, lower1
LEFT_EYE = (33, 160, 158, 133, 153, 144)
RIGHT_EYE = (362, 385, 387, 263, 373, 380)
MOUTH = (78, 13, 14, 308)  # left/right inner corners, upper/lower inner lip
DRAW_IDS = tuple(sorted(set(LEFT_EYE + RIGHT_EYE + MOUTH + (1, 152))))

CSV_COLUMNS = (
    "frame_index", "timestamp_ms", "face_valid", "pose_valid", "calibrated",
    "ear_left", "ear_right", "ear", "mar", "pitch_deg", "yaw_deg", "roll_deg",
)


def pixel_point(landmarks, index, width, height):
    point = landmarks[index]
    return np.array((point.x * width, point.y * height), dtype=np.float64)


def eye_aspect_ratio(landmarks, indices, width, height):
    p1, p2, p3, p4, p5, p6 = (
        pixel_point(landmarks, idx, width, height) for idx in indices
    )
    horizontal = np.linalg.norm(p1 - p4)
    if horizontal < 1e-6:
        return None
    return float((np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)) / (2 * horizontal))


def mouth_aspect_ratio(landmarks, width, height):
    left, upper, lower, right = (
        pixel_point(landmarks, idx, width, height) for idx in MOUTH
    )
    mouth_width = np.linalg.norm(left - right)
    if mouth_width < 1e-6:
        return None
    return float(np.linalg.norm(upper - lower) / mouth_width)


def project_to_rotation(basis):
    u, _, vt = np.linalg.svd(basis)
    rotation = u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt
    return rotation


def get_rotation(result):
    transforms = result.facial_transformation_matrixes
    if not transforms:
        return None
    matrix = np.asarray(transforms[0], dtype=np.float64)
    if matrix.size != 16:
        return None
    matrix = matrix.reshape(4, 4)
    if not np.isfinite(matrix).all():
        return None
    return project_to_rotation(matrix[:3, :3])


def mean_rotation(rotations):
    return project_to_rotation(np.sum(rotations, axis=0))


def relative_angles(rotation, neutral_rotation):
    relative = rotation @ neutral_rotation.T
    pitch, yaw, roll = cv2.RQDecomp3x3(relative)[0]
    return float(pitch), float(yaw), float(roll)


def draw_text(frame, text, x, y, color=(255, 255, 255), scale=0.65):
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2)


def main():
    if not MODEL_PATH.is_file():
        print(f"ERROR: Model missing: {MODEL_PATH}")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    file_name = f"features_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.csv"
    output_path = OUTPUT_DIR / file_name

    cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print("ERROR: Cannot open webcam")
        return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
        output_facial_transformation_matrixes=True,
    )

    start = previous = time.perf_counter()
    previous_timestamp = -1
    frame_count = 0
    valid_faces = 0
    neutral_rotation = None
    calibration_samples = []
    calibrating = False

    print("Integrated EAR + MAR + Head Pose feature extractor")
    print("Look straight and press C to calibrate head pose (25 valid frames)")
    print("R: reset calibration | Q: quit")
    print(f"CSV output: {output_path}")

    try:
        with output_path.open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            with mp.tasks.vision.FaceLandmarker.create_from_options(options) as detector:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        print("WARNING: Could not read webcam frame")
                        break
                    frame_count += 1
                    height, width = frame.shape[:2]
                    timestamp = max(
                        previous_timestamp + 1,
                        int((time.perf_counter() - start) * 1000),
                    )
                    previous_timestamp = timestamp

                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    result = detector.detect_for_video(image, timestamp)

                    row = {col: "" for col in CSV_COLUMNS}
                    row.update(frame_index=frame_count, timestamp_ms=timestamp,
                               face_valid=0, pose_valid=0, calibrated=int(neutral_rotation is not None))

                    status = "NO FACE DETECTED"
                    status_color = (0, 0, 255)
                    if result.face_landmarks:
                        valid_faces += 1
                        row["face_valid"] = 1
                        landmarks = result.face_landmarks[0]
                        left = eye_aspect_ratio(landmarks, LEFT_EYE, width, height)
                        right = eye_aspect_ratio(landmarks, RIGHT_EYE, width, height)
                        mar = mouth_aspect_ratio(landmarks, width, height)
                        if left is not None and right is not None:
                            row["ear_left"] = round(left, 6)
                            row["ear_right"] = round(right, 6)
                            row["ear"] = round((left + right) / 2, 6)
                        if mar is not None:
                            row["mar"] = round(mar, 6)

                        for idx in DRAW_IDS:
                            p = landmarks[idx]
                            x, y = int(p.x * width), int(p.y * height)
                            if 0 <= x < width and 0 <= y < height:
                                cv2.circle(frame, (x, y), 2, (255, 0, 255), -1)

                        rotation = get_rotation(result)
                        if rotation is None:
                            status = "FACE DETECTED - NO POSE MATRIX"
                            status_color = (0, 165, 255)
                        elif calibrating:
                            calibration_samples.append(rotation)
                            status = f"CALIBRATING {len(calibration_samples)}/{CALIBRATION_FRAMES}"
                            status_color = (0, 255, 255)
                            if len(calibration_samples) >= CALIBRATION_FRAMES:
                                neutral_rotation = mean_rotation(calibration_samples)
                                calibration_samples.clear()
                                calibrating = False
                                status = "CALIBRATION DONE"
                                row["calibrated"] = 1
                        elif neutral_rotation is None:
                            status = "PRESS C TO CALIBRATE HEAD POSE"
                            status_color = (0, 255, 255)
                        else:
                            pitch, yaw, roll = relative_angles(rotation, neutral_rotation)
                            row.update(pose_valid=1, calibrated=1,
                                       pitch_deg=round(pitch, 4),
                                       yaw_deg=round(yaw, 4),
                                       roll_deg=round(roll, 4))
                            status = "TRACKING"
                            status_color = (0, 255, 0)

                    writer.writerow(row)
                    # Flush periodically so an unexpected interruption loses fewer rows.
                    if frame_count % 30 == 0:
                        csv_file.flush()

                    now = time.perf_counter()
                    fps = 1 / (now - previous) if now > previous else 0.0
                    previous = now

                    draw_text(frame, f"FPS: {fps:.1f}", 20, 35)
                    draw_text(frame, status, 20, 68, status_color, 0.52)
                    if row["ear"] != "":
                        draw_text(frame, f"EAR: {row['ear']:.3f}", 20, 105, (0, 255, 0))
                    if row["mar"] != "":
                        draw_text(frame, f"MAR: {row['mar']:.3f}", 20, 140, (0, 255, 255))
                    if row["pose_valid"]:
                        draw_text(frame, f"Pitch: {row['pitch_deg']:+.1f}", 20, 183)
                        draw_text(frame, f"Yaw: {row['yaw_deg']:+.1f}", 20, 218)
                        draw_text(frame, f"Roll: {row['roll_deg']:+.1f}", 20, 253)
                    else:
                        draw_text(frame, "Pose: NOT CALIBRATED / UNAVAILABLE", 20, 183,
                                  (0, 165, 255), 0.49)
                    draw_text(frame, "C: calibrate | R: reset | Q: quit", 15,
                              height - 17, scale=0.52)
                    cv2.imshow("FCAJ - Integrated Feature Extractor", frame)

                    key = cv2.waitKey(1) & 0xFF
                    if key == ord("q"):
                        break
                    if key == ord("c"):
                        calibration_samples.clear()
                        calibrating = True
                        neutral_rotation = None
                        print("Calibrating: look straight, keep your head still...")
                    elif key == ord("r"):
                        calibration_samples.clear()
                        calibrating = False
                        neutral_rotation = None
                        print("Calibration cleared. Press C to recalibrate.")
    finally:
        cap.release()
        cv2.destroyAllWindows()

    duration = time.perf_counter() - start
    print(f"Total frames: {frame_count}")
    print(f"Frames with face: {valid_faces}")
    print(f"Average FPS: {frame_count / duration:.2f}" if duration else "Average FPS: N/A")
    print(f"CSV saved: {output_path}")
    print("Feature extractor closed successfully.")


if __name__ == "__main__":
    main()
