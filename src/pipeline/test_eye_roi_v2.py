
"""
FCAJ - Real-world Eye ROI Comparison V2

Compare:
    1. Baseline
    2. Tight ROI
    3. Tight ROI + CLAHE
    4. Aligned ROI + CLAHE

Input:
    Webcam or video file.

Output:
    outputs/eye_roi_v2/<run_timestamp>/

Original files and models remain untouched.
"""

import argparse
from datetime import datetime
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

from src.pipeline.eye_roi_preprocessor_v2 import (
    EyeROIPreprocessorV2
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]

MODEL_PATH = (
    PROJECT_ROOT
    / "models"
    / "mediapipe"
    / "face_landmarker.task"
)

OUTPUT_ROOT = (
    PROJECT_ROOT
    / "outputs"
    / "eye_roi_v2"
)

LEFT_EYE = (33, 160, 158, 133, 153, 144)

RIGHT_EYE = (362, 385, 387, 263, 373, 380)

VARIANT_NAMES = [
    "baseline",
    "tight",
    "tight_clahe",
    "aligned_clahe"
]


def get_eye_points(landmarks, indices, width, height):

    points = []

    for idx in indices:

        point = landmarks[idx]

        points.append([
            point.x * width,
            point.y * height
        ])

    return np.asarray(
        points,
        dtype=np.float32
    )


def create_comparison(eye_results, frame_index):

    cell_width = 180
    cell_height = 190

    canvas = np.zeros(
        (cell_height * 2, cell_width * 4, 3),
        dtype=np.uint8
    )

    for row, side in enumerate(["left", "right"]):

        for col, variant in enumerate(VARIANT_NAMES):

            x = col * cell_width
            y = row * cell_height

            label = f"{side.upper()} - {variant}"

            cv2.putText(
                canvas,
                label,
                (x + 5, y + 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.43,
                (255, 255, 255),
                1
            )

            roi = eye_results[side][variant]

            if roi is None:

                cv2.putText(
                    canvas,
                    "INVALID ROI",
                    (x + 25, y + 100),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (0, 0, 255),
                    2
                )

                continue

            image = np.clip(
                roi * 255,
                0,
                255
            ).astype(np.uint8)

            image = cv2.resize(
                image,
                (140, 140),
                interpolation=cv2.INTER_NEAREST
            )

            image = cv2.cvtColor(
                image,
                cv2.COLOR_GRAY2BGR
            )

            canvas[
                y + 35:y + 175,
                x + 20:x + 160
            ] = image

    cv2.putText(
        canvas,
        f"Frame: {frame_index}",
        (5, canvas.shape[0] - 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.4,
        (0, 255, 255),
        1
    )

    return canvas


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--source",
        default="0",
        help="Webcam index or video file path"
    )

    parser.add_argument(
        "--every",
        type=int,
        default=10,
        help="Process every N frames"
    )

    parser.add_argument(
        "--max-samples",
        type=int,
        default=12,
        help="Maximum comparison images to save"
    )

    args = parser.parse_args()

    if not MODEL_PATH.is_file():

        raise FileNotFoundError(
            f"MediaPipe model not found: {MODEL_PATH}"
        )

    source = (
        int(args.source)
        if args.source.isdigit()
        else args.source
    )

    if isinstance(source, int):

        cap = cv2.VideoCapture(
            source,
            cv2.CAP_DSHOW
        )

    else:

        cap = cv2.VideoCapture(source)

    if not cap.isOpened():

        raise RuntimeError(
            f"Cannot open video source: {source}"
        )

    run_name = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    output_dir = OUTPUT_ROOT / run_name

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    processor = EyeROIPreprocessorV2()

    options = mp.tasks.vision.FaceLandmarkerOptions(

        base_options=mp.tasks.BaseOptions(
            model_asset_path=str(MODEL_PATH)
        ),

        running_mode=mp.tasks.vision.RunningMode.IMAGE,

        num_faces=1,

        output_facial_transformation_matrixes=False
    )

    frame_index = 0
    sample_count = 0

    print("=" * 60)
    print("FCAJ REAL-WORLD EYE ROI COMPARISON V2")
    print("=" * 60)

    print(f"Source: {source}")
    print(f"Output: {output_dir}")
    print("Press Q to quit.")
    print("=" * 60)

    try:

        with mp.tasks.vision.FaceLandmarker.create_from_options(
            options
        ) as detector:

            while True:

                ok, frame = cap.read()

                if not ok:
                    print("Video ended or frame unavailable.")
                    break

                frame_index += 1

                cv2.imshow(
                    "FCAJ - Original Frame",
                    frame
                )

                if (
                    frame_index % max(1, args.every) != 0
                    and frame_index != 1
                ):

                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

                    continue

                height, width = frame.shape[:2]

                rgb = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB
                )

                mp_image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=rgb
                )

                result = detector.detect(mp_image)

                if not result.face_landmarks:

                    print(
                        f"Frame {frame_index}: No face detected"
                    )

                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

                    continue

                landmarks = result.face_landmarks[0]

                eye_indices = {
                    "left": LEFT_EYE,
                    "right": RIGHT_EYE
                }

                eye_results = {}

                for side, indices in eye_indices.items():

                    points = get_eye_points(
                        landmarks,
                        indices,
                        width,
                        height
                    )

                    eye_results[side] = (
                        processor.extract_variants(
                            frame,
                            points
                        )
                    )

                    # Draw landmarks on the original frame.
                    for point in points:

                        cv2.circle(
                            frame,
                            (
                                int(point[0]),
                                int(point[1])
                            ),
                            2,
                            (0, 255, 0),
                            -1
                        )

                comparison = create_comparison(
                    eye_results,
                    frame_index
                )

                cv2.imshow(
                    "FCAJ - Eye ROI Comparison",
                    comparison
                )

                save_path = (
                    output_dir
                    / f"comparison_{sample_count + 1:03d}.png"
                )

                cv2.imwrite(
                    str(save_path),
                    comparison
                )

                sample_count += 1

                print(
                    f"[SAVED] Sample {sample_count}: "
                    f"{save_path.name}"
                )

                if sample_count >= args.max_samples:

                    print("Maximum samples reached.")
                    break

                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    finally:

        cap.release()
        cv2.destroyAllWindows()

    print("\n" + "=" * 60)
    print("COMPARISON COMPLETED")
    print("=" * 60)

    print(f"Processed frames: {frame_index}")
    print(f"Saved samples: {sample_count}")
    print(f"Output directory: {output_dir}")


if __name__ == "__main__":
    main()
