
"""
FCAJ - MobileNetV3 ROI Comparison V2

Compare 4 eye ROI preprocessing strategies using
the existing SafeDrive MobileNetV3 checkpoint.

Variants:
    1. baseline
    2. tight
    3. tight_clahe
    4. aligned_clahe

Outputs:
    predictions.csv
    variant_summary.csv
    comparisons/*.png

No existing model or source file is modified.
"""

import sys
import csv
import time
import argparse

from pathlib import Path
from datetime import datetime
from collections import defaultdict

import cv2
import numpy as np
import torch
import mediapipe as mp

# ============================================================
# PROJECT PATHS
# ============================================================

ROOT = Path(__file__).resolve().parents[2]
SAFEDRIVE_ROOT = ROOT / "archive" / "reference" / "tmp_safedrive_repo"
SAFEDRIVE_SRC = SAFEDRIVE_ROOT / "src"

DEFAULT_MODEL = (
    ROOT
    / "models"
    / "pretrained"
    / "safedrive"
    / "mobilenet_webcam.pth"
)

LANDMARKER_CANDIDATES = [
    ROOT / "models" / "mediapipe" / "face_landmarker.task",
    ROOT / "models" / "face_landmarker.task",
    ROOT / "models" / "pretrained" / "safedrive" / "face_landmarker.task",
    SAFEDRIVE_ROOT / "models" / "face_landmarker.task",
]

OUTPUT_ROOT = ROOT / "outputs" / "mobilenet_roi_comparison"

# Import the original SafeDrive MobileNet implementation.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SAFEDRIVE_SRC) not in sys.path:
    sys.path.insert(0, str(SAFEDRIVE_SRC))

try:
    from mobilenet_model import (
        build_mobilenet,
        predict_eye_state,
        CLASS_NAMES
    )
except ImportError as exc:
    raise ImportError(
        "Cannot import SafeDrive MobileNet.\n"
        f"Expected source: {SAFEDRIVE_SRC / 'mobilenet_model.py'}"
    ) from exc

from src.pipeline.eye_roi_preprocessor_v2 import (
    EyeROIPreprocessorV2
)

# ============================================================
# MEDIAPIPE LANDMARKS
# ============================================================

LEFT_EYE = (33, 160, 158, 133, 153, 144)

RIGHT_EYE = (362, 385, 387, 263, 373, 380)

VARIANTS = [
    "baseline",
    "tight",
    "tight_clahe",
    "aligned_clahe"
]

# ============================================================
# MODEL LOADING
# ============================================================

def load_model(model_path, device):

    if not model_path.is_file():
        raise FileNotFoundError(
            f"MobileNet checkpoint not found: {model_path}"
        )

    print("\nLoading MobileNetV3-Small...")

    model = build_mobilenet(
        pretrained=False
    )

    checkpoint = torch.load(
        model_path,
        map_location=device,
        weights_only=True
    )

    # Support plain state_dict and common checkpoint wrappers.
    if isinstance(checkpoint, dict):

        if "model_state" in checkpoint:
            checkpoint = checkpoint["model_state"]

        elif "state_dict" in checkpoint:
            checkpoint = checkpoint["state_dict"]

    # Handle DataParallel checkpoints.
    if (
        isinstance(checkpoint, dict)
        and checkpoint
        and all(k.startswith("module.") for k in checkpoint)
    ):
        checkpoint = {
            k.replace("module.", "", 1): v
            for k, v in checkpoint.items()
        }

    model.load_state_dict(checkpoint)

    model.to(device)
    model.eval()

    print("MobileNetV3 loaded successfully!")
    print("Architecture: MobileNetV3-Small")
    print("Classes:", CLASS_NAMES)
    print("Device:", device)

    if device.type == "cuda":
        print("GPU:", torch.cuda.get_device_name(0))

    return model


# ============================================================
# LANDMARK EXTRACTION
# ============================================================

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


# ============================================================
# INFERENCE
# ============================================================

def run_prediction(model, roi, device):

    if roi is None:
        return None, None

    if device.type == "cuda":
        torch.cuda.synchronize(device)

    start = time.perf_counter()

    result = predict_eye_state(
        model,
        roi,
        device
    )

    if device.type == "cuda":
        torch.cuda.synchronize(device)

    elapsed_ms = (
        time.perf_counter() - start
    ) * 1000

    return result, elapsed_ms


# ============================================================
# COMPARISON IMAGE
# ============================================================

def create_comparison_image(
    results,
    frame_index
):

    cell_width = 260
    cell_height = 250

    canvas = np.zeros(
        (cell_height * 2, cell_width * 4, 3),
        dtype=np.uint8
    )

    for row, side in enumerate(["left", "right"]):

        for col, variant in enumerate(VARIANTS):

            x = col * cell_width
            y = row * cell_height

            cv2.putText(
                canvas,
                f"{side.upper()} - {variant}",
                (x + 8, y + 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (255, 255, 255),
                1
            )

            item = results.get(
                (side, variant)
            )

            if item is None:

                cv2.putText(
                    canvas,
                    "NO ROI",
                    (x + 70, y + 120),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 0, 255),
                    2
                )

                continue

            roi = item["roi"]

            image = np.clip(
                roi * 255,
                0,
                255
            ).astype(np.uint8)

            image = cv2.resize(
                image,
                (180, 160),
                interpolation=cv2.INTER_NEAREST
            )

            image = cv2.cvtColor(
                image,
                cv2.COLOR_GRAY2BGR
            )

            canvas[
                y + 35:y + 195,
                x + 40:x + 220
            ] = image

            prediction = item["prediction"]

            probabilities = prediction["probabilities"]

            label = prediction["class_name"]

            cv2.putText(
                canvas,
                f"Pred: {label}",
                (x + 8, y + 216),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.46,
                (0, 255, 0),
                1
            )

            cv2.putText(
                canvas,
                (
                    f"O:{probabilities[0]:.2f} "
                    f"H:{probabilities[1]:.2f} "
                    f"C:{probabilities[2]:.2f}"
                ),
                (x + 8, y + 238),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (255, 255, 0),
                1
            )

    cv2.putText(
        canvas,
        f"Frame: {frame_index}",
        (8, canvas.shape[0] - 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.4,
        (0, 255, 255),
        1
    )

    return canvas


# ============================================================
# SUMMARY
# ============================================================

def save_summary(rows, output_dir):

    summary_path = output_dir / "variant_summary.csv"

    summary_rows = []

    for variant in VARIANTS:

        selected = [
            row for row in rows
            if row["variant"] == variant
        ]

        if not selected:
            continue

        predictions = [
            int(row["class_id"])
            for row in selected
        ]

        confidences = [
            float(row["max_probability"])
            for row in selected
        ]

        closed_probs = [
            float(row["prob_closed"])
            for row in selected
        ]

        inference_times = [
            float(row["inference_ms"])
            for row in selected
        ]

        summary_rows.append({

            "variant": variant,

            "samples": len(selected),

            "open_count": predictions.count(0),

            "half_open_count": predictions.count(1),

            "closed_count": predictions.count(2),

            "mean_max_probability": np.mean(
                confidences
            ),

            "mean_closed_probability": np.mean(
                closed_probs
            ),

            "mean_inference_ms": np.mean(
                inference_times
            )

        })

    fields = [
        "variant",
        "samples",
        "open_count",
        "half_open_count",
        "closed_count",
        "mean_max_probability",
        "mean_closed_probability",
        "mean_inference_ms"
    ]

    with open(
        summary_path,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields
        )

        writer.writeheader()

        for row in summary_rows:
            writer.writerow(row)

    print("\nVARIANT SUMMARY")

    for row in summary_rows:

        print(
            f"{row['variant']:16s} | "
            f"N={row['samples']:4d} | "
            f"Confidence={row['mean_max_probability']:.4f} | "
            f"Closed={row['mean_closed_probability']:.4f} | "
            f"Time={row['mean_inference_ms']:.2f} ms"
        )

    return summary_rows


def calculate_agreement(rows):

    lookup = {}

    for row in rows:

        key = (
            row["frame_index"],
            row["side"],
            row["variant"]
        )

        lookup[key] = int(row["class_id"])

    baseline_matches = defaultdict(list)

    for row in rows:

        if row["variant"] == "baseline":
            continue

        key = (
            row["frame_index"],
            row["side"]
        )

        baseline_key = (
            row["frame_index"],
            row["side"],
            "baseline"
        )

        variant_key = (
            row["frame_index"],
            row["side"],
            row["variant"]
        )

        if (
            baseline_key in lookup
            and variant_key in lookup
        ):

            baseline_matches[row["variant"]].append(
                lookup[baseline_key] == lookup[variant_key]
            )

    print("\nAGREEMENT WITH BASELINE")

    for variant, matches in baseline_matches.items():

        if not matches:
            continue

        agreement = np.mean(matches) * 100

        print(
            f"{variant:16s}: {agreement:.2f}%"
        )


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="FCAJ MobileNetV3 ROI Comparison V2"
    )

    parser.add_argument(
        "--source",
        required=True,
        help="Input video path or webcam index"
    )

    parser.add_argument(
        "--model",
        default=str(DEFAULT_MODEL),
        help="MobileNet checkpoint path"
    )

    parser.add_argument(
        "--landmarker",
        default=None,
        help="MediaPipe face_landmarker.task path"
    )

    parser.add_argument(
        "--every",
        type=int,
        default=10,
        help="Process every N frames"
    )

    parser.add_argument(
        "--max-frames",
        type=int,
        default=0,
        help="Maximum processed frames; 0 = unlimited"
    )

    parser.add_argument(
        "--device",
        choices=["auto", "cuda", "cpu"],
        default="auto"
    )

    args = parser.parse_args()

    if args.every < 1:
        raise ValueError("--every must be >= 1")

    if args.device == "cuda":

        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is not available.")

        device = torch.device("cuda")

    elif args.device == "cpu":

        device = torch.device("cpu")

    else:

        device = torch.device(
            "cuda" if torch.cuda.is_available() else "cpu"
        )

    model_path = Path(args.model)

    model = load_model(
        model_path,
        device
    )

    # Locate MediaPipe task model.
    if args.landmarker:

        landmarker_path = Path(args.landmarker)

    else:

        landmarker_path = next(
            (
                path
                for path in LANDMARKER_CANDIDATES
                if path.is_file()
            ),
            None
        )

    if (
        landmarker_path is None
        or not landmarker_path.is_file()
    ):

        raise FileNotFoundError(
            "MediaPipe face_landmarker.task not found.\n"
            "Use --landmarker to specify its exact path."
        )

    # Input source.
    source = (
        int(args.source)
        if args.source.isdigit()
        else args.source
    )

    cap = cv2.VideoCapture(source)

    if not cap.isOpened():

        raise RuntimeError(
            f"Cannot open input: {source}"
        )

    # New independent output directory.
    run_id = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    output_dir = OUTPUT_ROOT / run_id

    comparison_dir = output_dir / "comparisons"

    comparison_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    processor = EyeROIPreprocessorV2()

    options = mp.tasks.vision.FaceLandmarkerOptions(

        base_options=mp.tasks.BaseOptions(
            model_asset_path=str(landmarker_path)
        ),

        running_mode=mp.tasks.vision.RunningMode.IMAGE,

        num_faces=1
    )

    rows = []

    frame_index = 0
    processed_frames = 0
    detected_faces = 0

    print("\n" + "=" * 65)
    print("FCAJ - MOBILENETV3 ROI COMPARISON V2")
    print("=" * 65)

    print("Input:", source)
    print("Model:", model_path)
    print("Landmarker:", landmarker_path)
    print("Device:", device)
    print("Output:", output_dir)

    try:

        with mp.tasks.vision.FaceLandmarker.create_from_options(
            options
        ) as detector:

            while True:

                success, frame = cap.read()

                if not success:
                    break

                frame_index += 1

                if frame_index % args.every != 0:
                    continue

                if (
                    args.max_frames > 0
                    and processed_frames >= args.max_frames
                ):
                    break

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
                    continue

                detected_faces += 1

                landmarks = result.face_landmarks[0]

                eye_configs = {
                    "left": LEFT_EYE,
                    "right": RIGHT_EYE
                }

                sample_results = {}

                for side, indices in eye_configs.items():

                    points = get_eye_points(
                        landmarks,
                        indices,
                        width,
                        height
                    )

                    variants = processor.extract_variants(
                        frame,
                        points
                    )

                    for variant in VARIANTS:

                        roi = variants[variant]

                        if roi is None:
                            continue

                        prediction, inference_ms = run_prediction(
                            model,
                            roi,
                            device
                        )

                        if prediction is None:
                            continue

                        probabilities = prediction[
                            "probabilities"
                        ]

                        item = {
                            "roi": roi,
                            "prediction": prediction
                        }

                        sample_results[
                            (side, variant)
                        ] = item

                        rows.append({

                            "frame_index": frame_index,

                            "timestamp_sec": (
                                frame_index
                                / max(cap.get(cv2.CAP_PROP_FPS), 1.0)
                            ),

                            "side": side,

                            "variant": variant,

                            "class_id": prediction["class_id"],

                            "class_name": prediction["class_name"],

                            "prob_open": probabilities[0],

                            "prob_half_open": probabilities[1],

                            "prob_closed": probabilities[2],

                            "max_probability": max(probabilities),

                            "inference_ms": inference_ms

                        })

                comparison = create_comparison_image(
                    sample_results,
                    frame_index
                )

                comparison_path = (
                    comparison_dir
                    / f"frame_{frame_index:06d}.png"
                )

                cv2.imwrite(
                    str(comparison_path),
                    comparison
                )

                processed_frames += 1

                print(
                    f"Frame {frame_index}: "
                    f"comparison saved"
                )

    finally:

        cap.release()

    # Save detailed predictions.
    predictions_path = output_dir / "predictions.csv"

    fields = [
        "frame_index",
        "timestamp_sec",
        "side",
        "variant",
        "class_id",
        "class_name",
        "prob_open",
        "prob_half_open",
        "prob_closed",
        "max_probability",
        "inference_ms"
    ]

    with open(
        predictions_path,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields
        )

        writer.writeheader()
        writer.writerows(rows)

    summary = save_summary(
        rows,
        output_dir
    )

    calculate_agreement(rows)

    print("\n" + "=" * 65)
    print("TEST COMPLETED")
    print("=" * 65)

    print("Frames processed:", processed_frames)
    print("Frames with face:", detected_faces)
    print("Prediction records:", len(rows))

    print("Predictions:", predictions_path)

    print(
        "Summary:",
        output_dir / "variant_summary.csv"
    )

    print("Comparisons:", comparison_dir)

    print("\nIMPORTANT:")
    print(
        "Confidence and agreement are NOT classification accuracy."
    )

    print(
        "Ground-truth labels are required to calculate accuracy."
    )


if __name__ == "__main__":
    main()
