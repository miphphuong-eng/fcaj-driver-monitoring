"""FCAJ NITYMED offline batch feature extractor V3.

Purpose
-------
Batch-process nested video folders (e.g. NITYMED yawning/microsleep,
male/female), preserve source metadata, support resumable extraction,
and write per-video CSVs plus incremental extraction reports.

Run from the FCAJ project root:
    python src/pipeline/batch_feature_extractor_v3.py --smoke-test --max-frames 150

After reviewing the smoke-test outputs, run the full dataset:
    python src/pipeline/batch_feature_extractor_v3.py

Re-run safely after interruption:
    python src/pipeline/batch_feature_extractor_v3.py

Force reprocessing:
    python src/pipeline/batch_feature_extractor_v3.py --overwrite

Optional reviewed head-pose reference intervals:
    python src/pipeline/batch_feature_extractor_v3.py \
        --reference-json data/labels/nitymed/neutral_reference.json

Important
---------
- Raw camera-coordinate head-pose angles are not driver-relative directions.
- Automatically estimated frequent-pose references are explicitly UNVERIFIED.
- Gaze values are approximate iris-position ratios, not gaze angles.
- No video frames or face images are saved.
- Source folder labels are metadata, NOT frame-level ground truth.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import mediapipe as mp
import numpy as np

# Running this file directly places src/pipeline on sys.path, so the existing
# sibling module remains importable without changing the user's package layout.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.pipeline.gaze_behavior_extractor import (
    LEFT_EYE,
    RIGHT_EYE,
    eye_aspect_ratio,
    mouth_aspect_ratio,
    estimate_gaze,
    get_rotation,
    project_rotation,
    relative_pose,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = ROOT / "models" / "mediapipe" / "face_landmarker.task"
DEFAULT_INPUT = ROOT / "data" / "raw" / "nitymed_full"
DEFAULT_OUTPUT = ROOT / "data" / "processed" / "features" / "nitymed_full"
DEFAULT_REPORT_DIR = ROOT / "data" / "metadata"

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".m4v"}

FIELDS = [
    "video_id",
    "source_relative_path",
    "behavior_group",
    "sex",
    "resolution",
    "source_fps",
    "source_frame_count",
    "frame_index",
    "timestamp_ms",
    "face_valid",
    "ear_left",
    "ear_right",
    "ear",
    "mar",
    "rotation_valid",
    "gaze_valid",
    "gaze_x_raw",
    "gaze_y_raw",
    "pitch_raw_deg",
    "yaw_raw_deg",
    "roll_raw_deg",
    "reference_type",
    "reference_verified",
    "reference_quality",
    "pose_valid",
    "pitch_deg",
    "yaw_deg",
    "roll_deg",
    "gaze_x_delta",
    "gaze_y_delta",
]


def rounded(value: float) -> float:
    return round(float(value), 6)


def angle_from(reference: np.ndarray, rotation: np.ndarray) -> float:
    """Angular distance in degrees between two rotation matrices."""
    cosine = np.clip(
        (np.trace(rotation @ reference.T) - 1.0) / 2.0,
        -1.0,
        1.0,
    )
    return float(np.degrees(np.arccos(cosine)))


def estimate_unverified_reference(
    rotations: dict[int, np.ndarray],
) -> tuple[np.ndarray | None, str]:
    """Estimate a frequent orientation; this is never verified neutral."""
    if len(rotations) < 10:
        return None, "insufficient_pose_frames"

    collection = list(rotations.values())
    reference = project_rotation(np.sum(collection, axis=0))

    for _ in range(4):
        distances = np.array(
            [angle_from(reference, rotation) for rotation in collection]
        )
        cutoff = min(25.0, max(8.0, float(np.percentile(distances, 60))))
        inliers = [
            rotation
            for rotation, distance in zip(collection, distances)
            if distance <= cutoff
        ]
        if len(inliers) < 10:
            break
        reference = project_rotation(np.sum(inliers, axis=0))

    median_deviation = float(
        np.median([angle_from(reference, rotation) for rotation in collection])
    )
    quality = "consistent" if median_deviation < 12 else "variable_posture"
    return reference, quality


def resolve_reference(
    rotations: dict[int, np.ndarray],
    times: dict[int, float],
    gaze_by_frame: dict[int, np.ndarray],
    interval: list[float] | tuple[float, float] | None,
    auto_reference: bool,
) -> tuple[np.ndarray | None, np.ndarray | None, str, bool, str]:
    """Resolve only a reviewed interval as verified; auto reference stays unverified."""
    if interval is not None:
        start, end = float(interval[0]), float(interval[1])
        selected = [
            index
            for index, timestamp in times.items()
            if start <= timestamp < end and index in rotations
        ]
        if len(selected) < 10:
            return (
                None,
                None,
                "manual_interval_insufficient",
                False,
                "insufficient_frames",
            )

        reference_rotation = project_rotation(
            np.sum([rotations[index] for index in selected], axis=0)
        )
        selected_gazes = [
            gaze_by_frame[index]
            for index in selected
            if index in gaze_by_frame
        ]
        reference_gaze = (
            np.median(np.array(selected_gazes), axis=0)
            if selected_gazes
            else None
        )
        return (
            reference_rotation,
            reference_gaze,
            "user_reviewed_interval",
            True,
            "user_reviewed",
        )

    if not auto_reference:
        return None, None, "not_calibrated", False, "not_calibrated"

    reference_rotation, quality = estimate_unverified_reference(rotations)
    if reference_rotation is None:
        return None, None, "unavailable", False, quality

    reference_gaze = (
        np.median(np.array(list(gaze_by_frame.values())), axis=0)
        if gaze_by_frame
        else None
    )
    return (
        reference_rotation,
        reference_gaze,
        "auto_frequent_pose_unverified",
        False,
        quality,
    )


def parse_reference_json(path: Path | None) -> dict[str, list[float]]:
    if path is None:
        return {}
    if not path.is_file():
        raise FileNotFoundError(f"Reference JSON not found: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Reference JSON must be a JSON object.")

    intervals: dict[str, list[float]] = {}
    for name, pair in data.items():
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(isinstance(value, (int, float)) for value in pair)
            or float(pair[1]) <= float(pair[0])
        ):
            raise ValueError(f"Invalid reference interval for {name}: {pair}")
        intervals[str(name)] = [float(pair[0]), float(pair[1])]
    return intervals


def get_interval_for_video(
    video: Path,
    relative_path: Path,
    intervals: dict[str, list[float]],
) -> list[float] | None:
    # Relative path is preferred; basename is supported for compatibility with V2.
    keys = [
        relative_path.as_posix(),
        video.name,
        video.stem,
    ]
    for key in keys:
        if key in intervals:
            return intervals[key]
    return None


def metadata_from_relative_path(relative_path: Path) -> tuple[str, str, str]:
    parts = relative_path.parts
    behavior = parts[0] if len(parts) >= 1 else "unknown"
    sex = parts[1] if len(parts) >= 2 else "unknown"
    resolution = parts[2] if len(parts) >= 3 else "unknown"
    return behavior, sex, resolution


def list_videos(input_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in input_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS
    )


def select_smoke_test_videos(videos: list[Path], input_dir: Path) -> list[Path]:
    """Select one deterministic video from each immediate category/sex/resolution leaf."""
    selected: dict[str, Path] = {}
    for video in videos:
        relative = video.relative_to(input_dir)
        key = "/".join(relative.parts[:3]) if len(relative.parts) >= 3 else str(relative.parent)
        selected.setdefault(key, video)
    return [selected[key] for key in sorted(selected)]


def expected_output_path(video: Path, input_dir: Path, output_dir: Path) -> Path:
    relative = video.relative_to(input_dir)
    return (output_dir / relative).with_suffix(".csv")


def existing_output_is_complete(
    output_path: Path,
    expected_source_frames: int,
    video_name: str,
) -> bool:
    """Skip only a readable output with the expected frame count and required columns."""
    if not output_path.is_file():
        return False

    try:
        with output_path.open("r", encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            if not reader.fieldnames or not set(FIELDS).issubset(reader.fieldnames):
                return False
            row_count = sum(1 for _ in reader)
        if expected_source_frames > 0 and row_count != expected_source_frames:
            return False
        if row_count <= 0:
            return False
        return True
    except (OSError, UnicodeDecodeError, csv.Error):
        return False


def write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def extract_video(
    video: Path,
    relative_path: Path,
    output_path: Path,
    detector: Any,
    max_frames: int,
    interval: list[float] | None,
    auto_reference: bool,
) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"OpenCV cannot open video: {video}")

    fps = float(cap.get(cv2.CAP_PROP_FPS))
    source_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    if not math.isfinite(fps) or fps <= 0:
        cap.release()
        raise RuntimeError(f"Invalid source FPS: {fps}")

    behavior, sex, resolution = metadata_from_relative_path(relative_path)
    rows: list[dict[str, Any]] = []
    rotations: dict[int, np.ndarray] = {}
    gazes: dict[int, np.ndarray] = {}
    times: dict[int, float] = {}
    started = time.perf_counter()
    decode_stopped = False

    try:
        while max_frames <= 0 or len(rows) < max_frames:
            ok, frame = cap.read()
            if not ok:
                decode_stopped = True
                break

            index = len(rows)  # zero-based internal frame index
            frame_height, frame_width = frame.shape[:2]

            # Use frame index / source FPS as the monotonic media timeline.
            # This avoids unreliable CAP_PROP_POS_MSEC values on some MP4 codecs.
            timestamp_ms = int(round(index * 1000.0 / fps))
            times[index] = timestamp_ms / 1000.0

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            detection = detector.detect_for_video(image, timestamp_ms)

            row: dict[str, Any] = {field: "" for field in FIELDS}
            row.update(
                video_id=video.name,
                source_relative_path=relative_path.as_posix(),
                behavior_group=behavior,
                sex=sex,
                resolution=resolution,
                source_fps=round(fps, 6),
                source_frame_count=source_count,
                frame_index=index + 1,
                timestamp_ms=timestamp_ms,
                face_valid=0,
                rotation_valid=0,
                gaze_valid=0,
                reference_verified=0,
                pose_valid=0,
            )

            if detection.face_landmarks:
                landmarks = detection.face_landmarks[0]
                row["face_valid"] = 1

                left_ear = eye_aspect_ratio(
                    landmarks, LEFT_EYE, frame_width, frame_height
                )
                right_ear = eye_aspect_ratio(
                    landmarks, RIGHT_EYE, frame_width, frame_height
                )
                ear = (
                    (left_ear + right_ear) / 2.0
                    if left_ear is not None and right_ear is not None
                    else None
                )
                mar = mouth_aspect_ratio(landmarks, frame_width, frame_height)

                for name, value in (
                    ("ear_left", left_ear),
                    ("ear_right", right_ear),
                    ("ear", ear),
                    ("mar", mar),
                ):
                    if value is not None and math.isfinite(float(value)):
                        row[name] = rounded(value)

                rotation = get_rotation(detection)
                if rotation is not None:
                    rotations[index] = rotation
                    row["rotation_valid"] = 1
                    raw_pitch, raw_yaw, raw_roll = cv2.RQDecomp3x3(rotation)[0]
                    row.update(
                        pitch_raw_deg=rounded(raw_pitch),
                        yaw_raw_deg=rounded(raw_yaw),
                        roll_raw_deg=rounded(raw_roll),
                    )

                gaze = estimate_gaze(
                    landmarks, frame_width, frame_height, ear
                )
                if gaze is not None and np.isfinite(gaze).all():
                    gazes[index] = np.asarray(gaze, dtype=np.float64)
                    row.update(
                        gaze_valid=1,
                        gaze_x_raw=rounded(gaze[0]),
                        gaze_y_raw=rounded(gaze[1]),
                    )

            rows.append(row)

            if len(rows) % 500 == 0:
                elapsed = max(time.perf_counter() - started, 1e-6)
                processing_fps = len(rows) / elapsed
                print(
                    f"    {video.name}: {len(rows)}/{source_count or '?'} "
                    f"frames | {processing_fps:.1f} processed FPS",
                    flush=True,
                )
    finally:
        cap.release()

    processed_frames = len(rows)
    intentionally_limited = max_frames > 0 and processed_frames >= max_frames

    ref_rotation, ref_gaze, ref_type, ref_verified, ref_quality = resolve_reference(
        rotations,
        times,
        gazes,
        interval,
        auto_reference,
    )

    for index, row in enumerate(rows):
        row["reference_type"] = ref_type
        row["reference_verified"] = int(ref_verified)
        row["reference_quality"] = ref_quality

        if ref_rotation is not None and index in rotations:
            pitch, yaw, roll = relative_pose(rotations[index], ref_rotation)
            row.update(
                pose_valid=1,
                pitch_deg=rounded(pitch),
                yaw_deg=rounded(yaw),
                roll_deg=rounded(roll),
            )

        if ref_gaze is not None and index in gazes:
            delta = gazes[index] - ref_gaze
            row.update(
                gaze_x_delta=rounded(delta[0]),
                gaze_y_delta=rounded(delta[1]),
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output_path.with_suffix(output_path.suffix + ".tmp")
    with temporary_output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temporary_output.replace(output_path)

    elapsed = time.perf_counter() - started
    if intentionally_limited:
        status = "partial_smoke_test"
    elif source_count > 0 and processed_frames != source_count:
        status = "completed_frame_count_mismatch"
    else:
        status = "completed"

    return {
        "video_id": video.name,
        "source_relative_path": relative_path.as_posix(),
        "behavior_group": behavior,
        "sex": sex,
        "resolution_folder": resolution,
        "source_fps": fps,
        "source_frame_count": source_count,
        "processed_frames": processed_frames,
        "frame_count_match": (
            processed_frames == source_count if source_count > 0 else None
        ),
        "video_width": width,
        "video_height": height,
        "actual_frame_width": frame_width if processed_frames else None,
        "actual_frame_height": frame_height if processed_frames else None,
        "face_valid_frames": sum(int(row["face_valid"]) for row in rows),
        "rotation_valid_frames": len(rotations),
        "gaze_valid_frames": len(gazes),
        "relative_pose_frames": sum(int(row["pose_valid"]) for row in rows),
        "reference_type": ref_type,
        "reference_verified": ref_verified,
        "reference_quality": ref_quality,
        "review_interval_sec": interval,
        "reached_end_of_stream": decode_stopped,
        "elapsed_processing_sec": round(elapsed, 2),
        "processing_fps": round(processed_frames / max(elapsed, 1e-6), 2),
        "output_csv": (
            str(output_path.relative_to(ROOT))
            if output_path.is_relative_to(ROOT)
            else str(output_path)
        ),
        "status": status,
        "warning": (
            "Automatic frequent-pose reference is NOT verified neutral. "
            "Gaze values are approximate iris ratios, not gaze angles."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="FCAJ recursive, resumable NITYMED batch feature extraction."
    )
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    parser.add_argument("--reference-json", type=Path, default=None)
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Process one video from each category/sex/resolution folder.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Process only the first N videos after sorting (0 = all).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Reprocess outputs even if a complete CSV already exists.",
    )
    parser.add_argument(
        "--no-auto-reference",
        action="store_true",
        help="Do not estimate frequent-pose references; keep only raw pose.",
    )
    args = parser.parse_args()

    input_dir = args.input_dir.resolve()
    output_dir = args.output_dir.resolve()
    model_path = args.model.resolve()
    report_dir = args.report_dir.resolve()

    if not input_dir.is_dir():
        parser.error(f"Input directory does not exist: {input_dir}")
    if not model_path.is_file():
        parser.error(f"MediaPipe model does not exist: {model_path}")
    if args.max_frames < 0:
        parser.error("--max-frames must be >= 0")
    if args.limit < 0:
        parser.error("--limit must be >= 0")

    try:
        intervals = parse_reference_json(
            args.reference_json.resolve() if args.reference_json else None
        )
    except Exception as exc:
        parser.error(str(exc))

    videos = list_videos(input_dir)
    if not videos:
        parser.error(f"No supported video files found under: {input_dir}")

    if args.smoke_test:
        videos = select_smoke_test_videos(videos, input_dir)
    if args.limit > 0:
        videos = videos[: args.limit]

    print("=" * 76)
    print("FCAJ BATCH FEATURE EXTRACTOR V3")
    print(f"Input       : {input_dir}")
    print(f"Output      : {output_dir}")
    print(f"Model       : {model_path}")
    print(f"Videos      : {len(videos)}")
    print(f"Max frames  : {args.max_frames or 'all'}")
    print(f"Overwrite   : {args.overwrite}")
    print(f"Auto ref    : {not args.no_auto_reference} (UNVERIFIED)")
    print("=" * 76)

    report_path = report_dir / "nitymed_v3_extraction_report.json"
    report_csv_path = report_dir / "nitymed_v3_extraction_report.csv"
    report: list[dict[str, Any]] = []

    # Load an existing report so resume runs retain earlier results for videos
    # that are not selected in a --limit or --smoke-test run.
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(previous, list):
                report = previous
        except (json.JSONDecodeError, OSError):
            print("WARNING: Existing report unreadable; creating a new report.")

    report_by_path = {
        item.get("source_relative_path"): item
        for item in report
        if isinstance(item, dict) and item.get("source_relative_path")
    }

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
        output_facial_transformation_matrixes=True,
    )

    failures = 0
    skipped = 0

    for index, video in enumerate(videos, start=1):
        relative_path = video.relative_to(input_dir)
        output_path = expected_output_path(video, input_dir, output_dir)
        source_cap = cv2.VideoCapture(str(video))
        expected_frames = (
            int(source_cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if source_cap.isOpened()
            else 0
        )
        source_cap.release()

        print(f"\n[{index}/{len(videos)}] {relative_path.as_posix()}")
        print(f"  Expected frames: {expected_frames}")

        if (
            not args.overwrite
            and args.max_frames == 0
            and existing_output_is_complete(
                output_path, expected_frames, video.name
            )
        ):
            skipped += 1
            previous_result = report_by_path.get(relative_path.as_posix())
            if previous_result is None:
                previous_result = {
                    "video_id": video.name,
                    "source_relative_path": relative_path.as_posix(),
                    "status": "skipped_existing_complete",
                    "output_csv": str(output_path.relative_to(ROOT))
                    if output_path.is_relative_to(ROOT)
                    else str(output_path),
                }
            else:
                previous_result = dict(previous_result)
                previous_result["status"] = "skipped_existing_complete"
            report_by_path[relative_path.as_posix()] = previous_result
            print("  SKIPPED: complete feature CSV already exists.")
        else:
            interval = get_interval_for_video(video, relative_path, intervals)
            try:
                # A new detector per video prevents temporal tracking state
                # from leaking between separate source videos.
                with mp.tasks.vision.FaceLandmarker.create_from_options(
                    options
                ) as detector:
                    result = extract_video(
                        video=video,
                        relative_path=relative_path,
                        output_path=output_path,
                        detector=detector,
                        max_frames=args.max_frames,
                        interval=interval,
                        auto_reference=not args.no_auto_reference,
                    )
                report_by_path[relative_path.as_posix()] = result
                print(
                    f"  {result['status'].upper()}: "
                    f"{result['processed_frames']} frames | "
                    f"face valid={result['face_valid_frames']} | "
                    f"ref={result['reference_type']}"
                )
                if result["status"] == "completed_frame_count_mismatch":
                    print(
                        "  WARNING: processed frame count differs from source metadata; "
                        "inspect this video before relying on its output."
                    )
            except Exception as exc:
                failures += 1
                report_by_path[relative_path.as_posix()] = {
                    "video_id": video.name,
                    "source_relative_path": relative_path.as_posix(),
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                }
                print(f"  FAILED: {type(exc).__name__}: {exc}")

        # Persist report after every video so interruption does not lose progress.
        report = sorted(
            report_by_path.values(),
            key=lambda item: item.get("source_relative_path", ""),
        )
        write_json_atomic(report_path, report)

        # CSV summary is convenient for quick inspection in Excel.
        summary_columns = [
            "video_id",
            "source_relative_path",
            "behavior_group",
            "sex",
            "resolution_folder",
            "source_fps",
            "source_frame_count",
            "processed_frames",
            "face_valid_frames",
            "rotation_valid_frames",
            "gaze_valid_frames",
            "reference_type",
            "reference_verified",
            "reference_quality",
            "elapsed_processing_sec",
            "processing_fps",
            "status",
            "error",
            "output_csv",
        ]
        summary_rows = [
            {column: item.get(column, "") for column in summary_columns}
            for item in report
        ]
        report_csv_path.parent.mkdir(parents=True, exist_ok=True)
        with report_csv_path.open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=summary_columns)
            writer.writeheader()
            writer.writerows(summary_rows)

    print("\n" + "=" * 76)
    print("BATCH EXTRACTION FINISHED")
    print(f"Selected videos : {len(videos)}")
    print(f"Skipped         : {skipped}")
    print(f"Failures        : {failures}")
    print(f"JSON report     : {report_path}")
    print(f"CSV report      : {report_csv_path}")
    print("=" * 76)

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
