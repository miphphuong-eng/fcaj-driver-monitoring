
import cv2
import time

def main():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    if not cap.isOpened():
        print("ERROR: Cannot open webcam.")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    previous_time = time.perf_counter()
    frame_count = 0

    print("Webcam started successfully.")
    print("Press Q to quit.")

    try:
        while True:
            success, frame = cap.read()

            if not success:
                print("ERROR: Cannot read frame.")
                break

            frame_count += 1

            current_time = time.perf_counter()
            elapsed = current_time - previous_time

            fps = 1.0 / elapsed if elapsed > 0 else 0.0
            previous_time = current_time

            height, width = frame.shape[:2]

            cv2.putText(
                frame,
                f"FPS: {fps:.1f}",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2,
            )

            cv2.putText(
                frame,
                f"Resolution: {width}x{height}",
                (20, 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (255, 255, 255),
                2,
            )

            cv2.imshow("FCAJ - Driver Monitoring", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:
        cap.release()
        cv2.destroyAllWindows()

    print(f"Total frames processed: {frame_count}")
    print("Webcam closed successfully.")


if __name__ == "__main__":
    main()
