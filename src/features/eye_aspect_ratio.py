
import cv2
import time
import numpy as np
import mediapipe as mp

MODEL_PATH = "models/mediapipe/face_landmarker.task"

# MediaPipe Face Mesh landmark indices
LEFT_EYE = [33, 160, 158, 133, 153, 144]
RIGHT_EYE = [362, 385, 387, 263, 373, 380]


def calculate_ear(landmarks, indices, width, height):
    points = []

    for idx in indices:
        landmark = landmarks[idx]
        points.append(
            np.array([
                landmark.x * width,
                landmark.y * height
            ])
        )

    p1, p2, p3, p4, p5, p6 = points

    vertical_1 = np.linalg.norm(p2 - p6)
    vertical_2 = np.linalg.norm(p3 - p5)
    horizontal = np.linalg.norm(p1 - p4)

    if horizontal < 1e-6:
        return None

    return (vertical_1 + vertical_2) / (2 * horizontal)


def main():
    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            model_asset_path=MODEL_PATH
        ),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1
    )

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    if not cap.isOpened():
        print("ERROR: Cannot open webcam.")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    start_time = time.perf_counter()
    previous_time = start_time
    frame_count = 0

    print("EAR monitoring started.")
    print("Press Q to quit.")

    try:
        with mp.tasks.vision.FaceLandmarker.create_from_options(
            options
        ) as detector:

            while True:
                success, frame = cap.read()

                if not success:
                    break

                frame_count += 1
                height, width = frame.shape[:2]

                rgb = cv2.cvtColor(
                    frame, cv2.COLOR_BGR2RGB
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb
                )

                timestamp_ms = int(
                    (time.perf_counter() - start_time) * 1000
                )

                result = detector.detect_for_video(
                    mp_image, timestamp_ms
                )

                if result.face_landmarks:
                    landmarks = result.face_landmarks[0]

                    left_ear = calculate_ear(
                        landmarks, LEFT_EYE, width, height
                    )
                    right_ear = calculate_ear(
                        landmarks, RIGHT_EYE, width, height
                    )

                    if left_ear is not None and right_ear is not None:
                        ear = (left_ear + right_ear) / 2

                        cv2.putText(
                            frame, f"EAR: {ear:.3f}",
                            (20, 70),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (0, 255, 0), 2
                        )

                    for idx in LEFT_EYE + RIGHT_EYE:
                        lm = landmarks[idx]
                        x = int(lm.x * width)
                        y = int(lm.y * height)

                        cv2.circle(
                            frame, (x, y), 3, (0, 255, 0), -1
                        )

                else:
                    cv2.putText(
                        frame, "NO FACE DETECTED",
                        (20, 70),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, (0, 0, 255), 2
                    )

                current_time = time.perf_counter()
                dt = current_time - previous_time
                previous_time = current_time

                fps = 1 / dt if dt > 0 else 0

                cv2.putText(
                    frame, f"FPS: {fps:.1f}",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, (255, 255, 255), 2
                )

                cv2.imshow("FCAJ - EAR Monitoring", frame)

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:
        cap.release()
        cv2.destroyAllWindows()

    duration = time.perf_counter() - start_time
    print(f"Total frames: {frame_count}")
    print(f"Average FPS: {frame_count / duration:.2f}")
    print("EAR monitoring closed successfully.")


if __name__ == "__main__":
    main()
