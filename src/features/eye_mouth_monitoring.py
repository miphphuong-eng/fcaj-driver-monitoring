
import cv2
import time
import numpy as np
import mediapipe as mp

MODEL_PATH = "models/mediapipe/face_landmarker.task"

LEFT_EYE = [33, 160, 158, 133, 153, 144]
RIGHT_EYE = [362, 385, 387, 263, 373, 380]

# Inner lip landmarks:
# mouth corners, upper inner lip, lower inner lip
MOUTH = [78, 13, 14, 308]


def get_point(landmarks, idx, width, height):
    lm = landmarks[idx]
    return np.array([
        lm.x * width,
        lm.y * height
    ], dtype=np.float32)


def calculate_ear(landmarks, indices, width, height):
    pts = [
        get_point(landmarks, idx, width, height)
        for idx in indices
    ]

    p1, p2, p3, p4, p5, p6 = pts

    vertical_1 = np.linalg.norm(p2 - p6)
    vertical_2 = np.linalg.norm(p3 - p5)
    horizontal = np.linalg.norm(p1 - p4)

    if horizontal < 1e-6:
        return None

    return (vertical_1 + vertical_2) / (2 * horizontal)


def calculate_mar(landmarks, width, height):
    left = get_point(landmarks, 78, width, height)
    right = get_point(landmarks, 308, width, height)
    upper = get_point(landmarks, 13, width, height)
    lower = get_point(landmarks, 14, width, height)

    mouth_width = np.linalg.norm(left - right)
    mouth_height = np.linalg.norm(upper - lower)

    if mouth_width < 1e-6:
        return None

    return mouth_height / mouth_width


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
        print("ERROR: Webcam not available.")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    start = time.perf_counter()
    previous = start
    frames = 0

    print("EAR + MAR Monitoring started.")
    print("Press Q to quit.")

    try:
        with mp.tasks.vision.FaceLandmarker.create_from_options(
            options
        ) as detector:

            while True:
                ok, frame = cap.read()

                if not ok:
                    break

                frames += 1
                h, w = frame.shape[:2]

                rgb = cv2.cvtColor(
                    frame, cv2.COLOR_BGR2RGB
                )

                image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb
                )

                timestamp = int(
                    (time.perf_counter() - start) * 1000
                )

                result = detector.detect_for_video(
                    image, timestamp
                )

                if result.face_landmarks:
                    landmarks = result.face_landmarks[0]

                    left_ear = calculate_ear(
                        landmarks, LEFT_EYE, w, h
                    )

                    right_ear = calculate_ear(
                        landmarks, RIGHT_EYE, w, h
                    )

                    mar = calculate_mar(
                        landmarks, w, h
                    )

                    if (
                        left_ear is not None
                        and right_ear is not None
                    ):
                        ear = (left_ear + right_ear) / 2

                        cv2.putText(
                            frame, f"EAR: {ear:.3f}",
                            (20, 75),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (0, 255, 0), 2
                        )

                    if mar is not None:
                        cv2.putText(
                            frame, f"MAR: {mar:.3f}",
                            (20, 115),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (0, 255, 255), 2
                        )

                    for idx in (
                        LEFT_EYE + RIGHT_EYE + MOUTH
                    ):
                        lm = landmarks[idx]

                        x = int(lm.x * w)
                        y = int(lm.y * h)

                        if 0 <= x < w and 0 <= y < h:
                            cv2.circle(
                                frame,
                                (x, y),
                                3,
                                (255, 0, 255),
                                -1
                            )

                else:
                    cv2.putText(
                        frame,
                        "NO FACE DETECTED",
                        (20, 75),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7, (0, 0, 255), 2
                    )

                now = time.perf_counter()
                dt = now - previous
                previous = now

                fps = 1 / dt if dt > 0 else 0

                cv2.putText(
                    frame,
                    f"FPS: {fps:.1f}",
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, (255, 255, 255), 2
                )

                cv2.imshow(
                    "FCAJ - EAR and MAR Monitoring",
                    frame
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:
        cap.release()
        cv2.destroyAllWindows()

    total_time = time.perf_counter() - start
    avg_fps = frames / total_time if total_time > 0 else 0

    print(f"Total frames: {frames}")
    print(f"Average FPS: {avg_fps:.2f}")
    print("Monitoring closed successfully.")


if __name__ == "__main__":
    main()
