"""FCAJ: relative head pose from MediaPipe facial transformation matrix.
Run python src/features/head_pose.py from the FCAJ checkout.
Keys: C calibrate (look straight), R reset, Q quit.
"""
import time
from pathlib import Path
import cv2
import mediapipe as mp
import numpy as np

MODEL_PATH = Path(__file__).resolve().parents[2] / 'models/mediapipe/face_landmarker.task'
CALIBRATION_FRAMES = 25
CAMERA_INDEX = 0
DRAW_LANDMARK_IDS = (1, 152, 33, 263, 61, 291)


def get_rotation(result):
    """Return proper 3x3 rotation from MediaPipe's face transform, or None."""
    transforms = result.facial_transformation_matrixes
    if not transforms:
        return None
    matrix = np.asarray(transforms[0], dtype=np.float64)
    if matrix.size != 16:
        return None
    matrix = matrix.reshape(4, 4)
    if not np.isfinite(matrix).all():
        return None
    basis = matrix[:3, :3]
    # Project the basis onto SO(3) to remove small scaling/shear artifacts.
    u, _, vt = np.linalg.svd(basis)
    fix = np.diag([1.0, 1.0, np.linalg.det(u @ vt)])
    rotation = u @ fix @ vt
    return rotation


def mean_rotation(rotations):
    u, _, vt = np.linalg.svd(np.sum(rotations, axis=0))
    return u @ np.diag([1.0, 1.0, np.linalg.det(u @ vt)]) @ vt


def relative_euler(rotation, neutral_rotation):
    # Rotation difference, NOT subtraction of absolute Euler angles.
    relative = rotation @ neutral_rotation.T
    pitch, yaw, roll = cv2.RQDecomp3x3(relative)[0]
    return float(pitch), float(yaw), float(roll)


def main():
    if not MODEL_PATH.is_file():
        print(f'ERROR: Model not found: {MODEL_PATH.resolve()}')
        return

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
        output_facial_transformation_matrixes=True,
    )
    cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print('ERROR: Cannot open webcam')
        return
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    start = last_frame = time.perf_counter()
    last_timestamp = -1
    frames = 0
    neutral_rotation = None
    samples = []
    calibrating = False
    print('Press C to calibrate while looking straight; R to reset; Q to quit.')

    try:
        with mp.tasks.vision.FaceLandmarker.create_from_options(options) as detector:
            while True:
                success, frame = cap.read()
                if not success:
                    print('ERROR: Frame read failed')
                    break
                frames += 1
                h, w = frame.shape[:2]
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                timestamp = max(last_timestamp + 1, int((time.perf_counter() - start) * 1000))
                last_timestamp = timestamp
                result = detector.detect_for_video(mp_image, timestamp)

                status = 'NO FACE DETECTED'
                details = []
                color = (0, 0, 255)
                if result.face_landmarks:
                    for idx in DRAW_LANDMARK_IDS:
                        pt = result.face_landmarks[0][idx]
                        x, y = int(pt.x * w), int(pt.y * h)
                        if 0 <= x < w and 0 <= y < h:
                            cv2.circle(frame, (x, y), 3, (255, 0, 255), -1)

                    rotation = get_rotation(result)
                    if rotation is None:
                        status = 'FACE DETECTED - NO POSE MATRIX'
                    elif calibrating:
                        samples.append(rotation)
                        color = (0, 255, 255)
                        status = f'CALIBRATING: {len(samples)}/{CALIBRATION_FRAMES}'
                        if len(samples) >= CALIBRATION_FRAMES:
                            neutral_rotation = mean_rotation(samples)
                            samples.clear()
                            calibrating = False
                            status = 'CALIBRATION DONE'
                    elif neutral_rotation is None:
                        status = 'LOOK STRAIGHT, PRESS C'
                        color = (0, 255, 255)
                    else:
                        pitch, yaw, roll = relative_euler(rotation, neutral_rotation)
                        status = 'RELATIVE HEAD POSE'
                        color = (0, 255, 0)
                        details = [f'Pitch: {pitch:+.1f} deg',
                                   f'Yaw: {yaw:+.1f} deg',
                                   f'Roll: {roll:+.1f} deg']

                now = time.perf_counter()
                fps = 1.0 / (now - last_frame) if now > last_frame else 0.0
                last_frame = now
                cv2.putText(frame, f'FPS: {fps:.1f}', (20, 35),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
                cv2.putText(frame, status, (20, 75),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.60, color, 2)
                for i, line in enumerate(details):
                    cv2.putText(frame, line, (20, 115 + 38*i),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.72, color, 2)
                cv2.putText(frame, 'C: calibrate | R: reset | Q: quit',
                            (15, h - 18), cv2.FONT_HERSHEY_SIMPLEX,
                            0.55, (255, 255, 255), 1)
                cv2.imshow('FCAJ - Head Pose (MediaPipe Matrix)', frame)
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q'):
                    break
                if key == ord('c'):
                    samples.clear()
                    calibrating = True
                    neutral_rotation = None
                elif key == ord('r'):
                    samples.clear()
                    calibrating = False
                    neutral_rotation = None
    finally:
        cap.release()
        cv2.destroyAllWindows()

    duration = time.perf_counter() - start
    print(f'Total frames: {frames}')
    print(f'Average FPS: {frames / duration:.2f}' if duration > 0 else 'Average FPS: N/A')
    print('Head Pose Monitoring closed.')


if __name__ == '__main__':
    main()
