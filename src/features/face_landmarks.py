
import cv2
import time
import mediapipe as mp
from pathlib import Path

# =========================
# CONFIGURATION
# =========================

MODEL_PATH = Path(
    "models/mediapipe/face_landmarker.task"
)

CAMERA_ID = 0
FRAME_WIDTH = 640
FRAME_HEIGHT = 480

# =========================
# MEDIAPIPE SETUP
# =========================

BaseOptions = mp.tasks.BaseOptions
FaceLandmarker = mp.tasks.vision.FaceLandmarker
FaceLandmarkerOptions = mp.tasks.vision.FaceLandmarkerOptions
VisionRunningMode = mp.tasks.vision.RunningMode

options = FaceLandmarkerOptions(
    base_options=BaseOptions(
        model_asset_path=str(MODEL_PATH)
    ),
    running_mode=VisionRunningMode.VIDEO,
    num_faces=1,
)

# =========================
# MAIN
# =========================

def main():

    if not MODEL_PATH.exists():
        print("ERROR: MediaPipe model not found.")
        return

    cap = cv2.VideoCapture(
        CAMERA_ID,
        cv2.CAP_DSHOW
    )

    if not cap.isOpened():
        print("ERROR: Cannot open webcam.")
        return

    cap.set(
        cv2.CAP_PROP_FRAME_WIDTH,
        FRAME_WIDTH
    )

    cap.set(
        cv2.CAP_PROP_FRAME_HEIGHT,
        FRAME_HEIGHT
    )

    print("Webcam started.")
    print("Press Q to quit.")

    start_time = time.perf_counter()
    previous_time = start_time

    frame_count = 0

    try:
        with FaceLandmarker.create_from_options(
            options
        ) as landmarker:

            while True:

                success, frame = cap.read()

                if not success:
                    print("Cannot read frame.")
                    break

                frame_count += 1

                rgb_frame = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb_frame
                )

                timestamp_ms = int(
                    (time.perf_counter() - start_time)
                    * 1000
                )

                result = landmarker.detect_for_video(
                    mp_image,
                    timestamp_ms
                )

                height, width = frame.shape[:2]

                if result.face_landmarks:

                    landmarks = result.face_landmarks[0]

                    for landmark in landmarks:

                        x = int(landmark.x * width)
                        y = int(landmark.y * height)

                        if (
                            0 <= x < width
                            and 0 <= y < height
                        ):
                            cv2.circle(
                                frame,
                                (x, y),
                                1,
                                (0, 255, 0),
                                -1
                            )

                    status = "FACE DETECTED"
                    color = (0, 255, 0)

                    landmark_count = len(landmarks)

                else:

                    status = "NO FACE DETECTED"
                    color = (0, 0, 255)
                    landmark_count = 0

                current_time = time.perf_counter()

                elapsed = (
                    current_time - previous_time
                )

                fps = (
                    1.0 / elapsed
                    if elapsed > 0
                    else 0
                )

                previous_time = current_time

                cv2.putText(
                    frame,
                    status,
                    (20, 35),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    color,
                    2
                )

                cv2.putText(
                    frame,
                    f"Landmarks: {landmark_count}",
                    (20, 70),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (255, 255, 255),
                    2
                )

                cv2.putText(
                    frame,
                    f"FPS: {fps:.1f}",
                    (20, 105),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (255, 255, 255),
                    2
                )

                cv2.imshow(
                    "FCAJ - Facial Landmarks",
                    frame
                )

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:
        cap.release()
        cv2.destroyAllWindows()

    total_time = time.perf_counter() - start_time

    average_fps = (
        frame_count / total_time
        if total_time > 0
        else 0
    )

    print(f"Total frames: {frame_count}")
    print(f"Average FPS: {average_fps:.2f}")
    print("Pipeline closed successfully.")


if __name__ == "__main__":
    main()
