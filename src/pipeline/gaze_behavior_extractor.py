"""FCAJ prototype: EAR + MAR + calibrated head pose + approximate gaze + manual labels.

Copy to src/pipeline/gaze_behavior_extractor.py and run from anywhere:
    python src/pipeline/gaze_behavior_extractor.py

C: calibrate 25 valid frames while looking directly at camera (head + gaze).
R: clear calibration. 0-7: select manual action label. Q: quit.

These are *acted behavior labels*, not ground-truth driver drowsiness or
road/mirror gaze. There is no video recording: only numerical CSV and key events.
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
FRAME_WIDTH, FRAME_HEIGHT = 640, 480
CALIBRATION_FRAMES = 25
TRANSITION_MS = 350  # Flag time around manual key presses; do not trust boundary labels.
# Provisional safeguard only; not validated as a universal eye openness cutoff.
GAZE_MIN_EAR = 0.12

# Outer, upper1, upper2, inner, lower2, lower1 (same as previous extractor).
LEFT_EYE = (33, 160, 158, 133, 153, 144)
RIGHT_EYE = (362, 385, 387, 263, 373, 380)
MOUTH = (78, 13, 14, 308)
# Face Landmarker 478-point topology: iris indices 468-472 and 473-477.
IRIS_A = (468, 469, 470, 471, 472)
IRIS_B = (473, 474, 475, 476, 477)
# Two horizontal and two vertical reference points on each eye.
EYE_REGION_A = (33, 133, 159, 145)
EYE_REGION_B = (362, 263, 386, 374)
LABELS = {
    "0": "UNLABELED", "1": "NORMAL", "2": "TALKING", "3": "SMILING",
    "4": "MIRROR_CHECK_SIM", "5": "EYES_CLOSED_SIM",
    "6": "YAWNING_SIM", "7": "LOOKING_AWAY_SIM",
}

CSV_COLUMNS = [
    "frame_index", "timestamp_ms", "face_valid", "pose_valid", "calibrated",
    "ear_left", "ear_right", "ear", "mar", "pitch_deg", "yaw_deg", "roll_deg",
    "gaze_valid", "gaze_x_raw", "gaze_y_raw", "gaze_x_delta", "gaze_y_delta",
    "behavior_label", "label_transition", "label_changed_at_ms",
]


def pixel_point(landmarks, index, width, height):
    p = landmarks[index]
    return np.array([p.x * width, p.y * height], dtype=np.float64)


def eye_aspect_ratio(landmarks, indices, width, height):
    p1, p2, p3, p4, p5, p6 = [
        pixel_point(landmarks, idx, width, height) for idx in indices
    ]
    span = np.linalg.norm(p1 - p4)
    if span < 1e-6:
        return None
    return float((np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)) / (2 * span))


def mouth_aspect_ratio(landmarks, width, height):
    left, upper, lower, right = [pixel_point(landmarks, i, width, height) for i in MOUTH]
    denom = np.linalg.norm(left - right)
    if denom < 1e-6:
        return None
    return float(np.linalg.norm(upper - lower) / denom)


def gaze_ratio(landmarks, width, height, iris, eye_region):
    """Pupil/iris center position relative to visible eye bounds, not visual gaze angle.

    x = 0..1 from image-left eye corner to image-right eye corner;
    y = 0..1 from approximate top to bottom eyelid points.
    Values are not clipped so tracking outliers remain visible for QA.
    """
    if len(landmarks) < 478:
        return None
    iris_xy = np.mean([pixel_point(landmarks, k, width, height) for k in iris], axis=0)
    a, b, upper, lower = [pixel_point(landmarks, k, width, height) for k in eye_region]
    x0, x1 = sorted((float(a[0]), float(b[0])))
    y0, y1 = sorted((float(upper[1]), float(lower[1])))
    if (x1 - x0) < 4 or (y1 - y0) < 2:
        return None
    return ((float(iris_xy[0]) - x0) / (x1 - x0),
            (float(iris_xy[1]) - y0) / (y1 - y0))


def estimate_gaze(landmarks, width, height, ear):
    if ear is None or ear < GAZE_MIN_EAR:
        return None
    ga = gaze_ratio(landmarks, width, height, IRIS_A, EYE_REGION_A)
    gb = gaze_ratio(landmarks, width, height, IRIS_B, EYE_REGION_B)
    if ga is None or gb is None:
        return None
    average = (np.array(ga) + np.array(gb)) / 2.0
    if not np.isfinite(average).all():
        return None
    return average


def project_rotation(basis):
    u, _, vt = np.linalg.svd(basis)
    return u @ np.diag([1., 1., np.linalg.det(u @ vt)]) @ vt


def get_rotation(result):
    transforms = result.facial_transformation_matrixes
    if not transforms:
        return None
    mat = np.asarray(transforms[0], dtype=np.float64)
    if mat.size != 16 or not np.isfinite(mat).all():
        return None
    return project_rotation(mat.reshape(4, 4)[:3, :3])


def relative_pose(rotation, neutral):
    return tuple(float(v) for v in cv2.RQDecomp3x3(rotation @ neutral.T)[0])


def text_at(frame, value, x, y, color=(255, 255, 255), scale=0.58):
    cv2.putText(frame, str(value), (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2)


def main():
    if not MODEL_PATH.is_file():
        print(f"ERROR: model missing: {MODEL_PATH}")
        return
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    session = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    feature_path = OUTPUT_DIR / f"gaze_features_{session}.csv"
    event_path = OUTPUT_DIR / f"label_events_{session}.csv"

    cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print("ERROR: cannot open webcam")
        return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
        output_facial_transformation_matrixes=True,
    )
    base_rotation = None
    base_gaze = None
    calibration_rotations = []
    calibration_gazes = []
    calibrating = False
    behavior = LABELS["0"]
    behavior_changed_ms = 0
    started = previous = time.perf_counter()
    last_timestamp = -1
    frames = 0
    faces = 0
    print("FCAJ: EAR + MAR + Head Pose + approximate Iris Gaze + Manual Behavior Labels")
    print("C: calibrate (look straight) | R: reset | 0-7: label | Q: quit")
    print("Labels:", LABELS)
    print("No video is saved, only numeric features and key press timestamps.")

    try:
        with (feature_path.open("w", encoding="utf-8", newline="") as csv_file,
              event_path.open("w", encoding="utf-8", newline="") as event_file):
            csv_writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
            csv_writer.writeheader()
            event_writer = csv.DictWriter(event_file, fieldnames=("timestamp_ms", "frame_index", "event", "value"))
            event_writer.writeheader()
            with mp.tasks.vision.FaceLandmarker.create_from_options(options) as detector:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        print("WARNING: webcam frame unavailable")
                        break
                    frames += 1
                    h, w = frame.shape[:2]
                    timestamp_ms = max(last_timestamp + 1, int((time.perf_counter() - started) * 1000))
                    last_timestamp = timestamp_ms
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    result = detector.detect_for_video(image, timestamp_ms)
                    row = {col: "" for col in CSV_COLUMNS}
                    row.update(frame_index=frames, timestamp_ms=timestamp_ms, face_valid=0,
                               pose_valid=0, calibrated=int(base_rotation is not None),
                               gaze_valid=0, behavior_label=behavior,
                               label_transition=int(timestamp_ms - behavior_changed_ms < TRANSITION_MS),
                               label_changed_at_ms=behavior_changed_ms)
                    status = "NO FACE"
                    if result.face_landmarks:
                        faces += 1
                        row["face_valid"] = 1
                        points = result.face_landmarks[0]
                        a = eye_aspect_ratio(points, LEFT_EYE, w, h)
                        b = eye_aspect_ratio(points, RIGHT_EYE, w, h)
                        mouth = mouth_aspect_ratio(points, w, h)
                        ear = (a + b) / 2 if a is not None and b is not None else None
                        for key, value in (("ear_left", a), ("ear_right", b), ("ear", ear), ("mar", mouth)):
                            if value is not None:
                                row[key] = round(value, 6)
                        gaze = estimate_gaze(points, w, h, ear)
                        if gaze is not None:
                            row.update(gaze_valid=1, gaze_x_raw=round(float(gaze[0]), 6),
                                       gaze_y_raw=round(float(gaze[1]), 6))
                        rotation = get_rotation(result)
                        if calibrating and rotation is not None and gaze is not None:
                            calibration_rotations.append(rotation)
                            calibration_gazes.append(gaze)
                            status = f"CALIBRATING {len(calibration_rotations)}/{CALIBRATION_FRAMES}"
                            if len(calibration_rotations) >= CALIBRATION_FRAMES:
                                base_rotation = project_rotation(np.sum(calibration_rotations, axis=0))
                                base_gaze = np.median(np.array(calibration_gazes), axis=0)
                                calibrating = False
                                calibration_rotations.clear()
                                calibration_gazes.clear()
                                row["calibrated"] = 1
                                status = "CALIBRATION DONE"
                                event_writer.writerow({"timestamp_ms": timestamp_ms, "frame_index": frames,
                                                       "event": "CALIBRATION", "value": "DONE"})
                        elif calibrating:
                            status = "CALIBRATING: EYES OPEN, LOOK STRAIGHT"
                        elif base_rotation is None:
                            status = "PRESS C: CALIBRATE"
                        else:
                            status = "TRACKING"
                            if rotation is not None:
                                pitch, yaw, roll = relative_pose(rotation, base_rotation)
                                row.update(pose_valid=1, calibrated=1,
                                           pitch_deg=round(pitch, 4), yaw_deg=round(yaw, 4),
                                           roll_deg=round(roll, 4))
                            if gaze is not None and base_gaze is not None:
                                delta = gaze - base_gaze
                                row.update(gaze_x_delta=round(float(delta[0]), 6),
                                           gaze_y_delta=round(float(delta[1]), 6))
                        for idx in (33, 133, 362, 263, 1, 152, 78, 308, 468, 473):
                            if idx >= len(points):
                                continue
                            p = points[idx]
                            px, py = int(p.x * w), int(p.y * h)
                            if 0 <= px < w and 0 <= py < h:
                                cv2.circle(frame, (px, py), 2, (255, 0, 255), -1)

                    csv_writer.writerow(row)
                    if frames % 30 == 0:
                        csv_file.flush()
                        event_file.flush()
                    now = time.perf_counter()
                    fps = 1 / (now - previous) if now > previous else 0
                    previous = now
                    text_at(frame, f"FPS: {fps:.1f}  {status}", 12, 27, (0, 255, 0), 0.52)
                    if row["ear"] != "":
                        text_at(frame, f"EAR: {row['ear']:.3f} MAR: {row['mar']:.3f}", 12, 54, (255, 255, 255), 0.56)
                    if row["pose_valid"]:
                        text_at(frame, f"P/Y/R: {row['pitch_deg']:+.1f} / {row['yaw_deg']:+.1f} / {row['roll_deg']:+.1f}",
                                12, 81, (255, 255, 255), 0.52)
                    if row["gaze_x_delta"] != "":
                        text_at(frame, f"Gaze dx/dy: {row['gaze_x_delta']:+.3f} / {row['gaze_y_delta']:+.3f}",
                                12, 108, (0, 255, 255), 0.55)
                    else:
                        text_at(frame, "Gaze: unavailable / not calibrated", 12, 108,
                                (0, 165, 255), 0.5)
                    text_at(frame, f"LABEL: {behavior}", 12, h - 48, (0, 255, 255), 0.56)
                    text_at(frame, "C cal R reset | 0-7 label | Q quit", 12, h - 18,
                            (255, 255, 255), 0.48)
                    cv2.imshow("FCAJ - Gaze & Behavior Prototype", frame)
                    key = cv2.waitKey(1) & 0xFF
                    if key == ord("q"):
                        break
                    if key == ord("c"):
                        calibrating = True
                        base_rotation = None
                        base_gaze = None
                        calibration_rotations.clear()
                        calibration_gazes.clear()
                        event_writer.writerow({"timestamp_ms": timestamp_ms, "frame_index": frames,
                                               "event": "CALIBRATION", "value": "START"})
                        print("Calibrating: hold head still and look straight with eyes open")
                    elif key == ord("r"):
                        calibrating = False
                        base_rotation = None
                        base_gaze = None
                        calibration_rotations.clear()
                        calibration_gazes.clear()
                        event_writer.writerow({"timestamp_ms": timestamp_ms, "frame_index": frames,
                                               "event": "CALIBRATION", "value": "RESET"})
                        print("Calibration reset")
                    elif 48 <= key <= 55:
                        new_label = LABELS[chr(key)]
                        if new_label != behavior:
                            behavior = new_label
                            behavior_changed_ms = timestamp_ms
                            event_writer.writerow({"timestamp_ms": timestamp_ms, "frame_index": frames,
                                                   "event": "LABEL_CHANGED", "value": behavior})
                            print(f"{timestamp_ms/1000:.2f}s: label -> {behavior}")
    finally:
        cap.release()
        cv2.destroyAllWindows()
    elapsed = time.perf_counter() - started
    print(f"Frames: {frames} | With face: {faces} | Average FPS: {frames/elapsed:.2f}")
    print("Features saved:", feature_path)
    print("Label events saved:", event_path)
    print("Reminder: simulated labels are not verified drowsiness/distraction ground truth")


if __name__ == "__main__":
    main()
