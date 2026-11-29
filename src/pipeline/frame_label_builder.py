"""FCAJ Frame-Level Label Builder.

Joins extracted per-frame feature CSVs with verified interval annotations.

Run from FCAJ project root:
    python src/pipeline/frame_label_builder.py

Test only first four feature videos:
    python src/pipeline/frame_label_builder.py --limit-videos 4

Only after annotation validation passes, the builder creates:
    data/processed/datasets/nitymed/frame_level_master.csv
    data/processed/datasets/nitymed/dataset_build_report.json
    data/processed/datasets/nitymed/video_coverage.csv
    data/processed/datasets/nitymed/label_distribution.csv

Label semantics:
- Annotation intervals are interpreted as [start_sec, end_sec).
- NORMAL means all four behavior targets are 0 and target_normal=1.
- A behavior interval marks the listed behavior(s) positive; other behavior
  targets are 0 within that human-reviewed interval.
- Overlapping behavior intervals are combined (multi-hot OR).
- UNCERTAIN and unannotated frames have unknown targets (blank in CSV),
  label_mask=0, and are excluded from supervised loss.
- Source folder category (yawning/microsleep) is metadata only, never a frame label.
- Face/feature validity is kept separately from label validity.
"""

from __future__ import annotations

import argparse
import sys
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.pipeline.annotation_validator import (
    BEHAVIOR_LABELS,
    DEFAULT_ANNOTATION_DIR,
    DEFAULT_FEATURE_DIR,
    ROOT,
    validate_annotation_dataset,
)

DEFAULT_OUTPUT_DIR = ROOT / "data" / "processed" / "datasets" / "nitymed"
REQUIRED_FEATURE_COLUMNS = {"video_id", "frame_index", "timestamp_ms"}
LABEL_COLUMNS = [
    "target_yawning",
    "target_eye_closure",
    "target_head_nod",
    "target_head_turn",
    "target_microsleep",
]
LABEL_TO_COLUMN = {
    "YAWNING": "target_yawning",
    "EYE_CLOSURE": "target_eye_closure",
    "HEAD_NOD": "target_head_nod",
    "HEAD_TURN": "target_head_turn",
    "MICROSLEEP": "target_microsleep",
}
MASK_COLUMNS = [f"mask_{name.removeprefix('target_')}" for name in LABEL_COLUMNS]


def read_annotations(annotation_dir: Path) -> dict[str, list[dict[str, Any]]]:
    annotations: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for path in sorted(annotation_dir.glob("*_verified.csv")):
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        for row_number, row in df.iterrows():
            video_id = Path(str(row["video_id"]).strip()).name
            labels = [
                label.strip().upper()
                for label in str(row["labels"]).split("|")
                if label.strip()
            ]
            annotations[video_id].append({
                "annotation_id": f"{path.name}:{row_number + 2}",
                "start_sec": float(row["start_sec"]),
                "end_sec": float(row["end_sec"]),
                "labels": labels,
                "review_status": str(row["review_status"]).strip(),
                "annotation_source": str(row["annotation_source"]).strip(),
            })
    return annotations


def get_feature_video_id(df: pd.DataFrame, path: Path) -> str:
    if "video_id" in df.columns and len(df):
        return Path(str(df.iloc[0]["video_id"])).name
    return path.stem + ".mp4"


def assign_interval_labels(
    frame_df: pd.DataFrame,
    annotations: list[dict[str, Any]],
) -> pd.DataFrame:
    result = frame_df.copy()
    timestamps = pd.to_numeric(result["timestamp_ms"], errors="coerce").to_numpy() / 1000.0
    row_count = len(result)

    targets = {column: np.full(row_count, np.nan, dtype=float) for column in LABEL_COLUMNS}
    target_normal = np.full(row_count, np.nan, dtype=float)
    label_mask = np.zeros(row_count, dtype=np.int8)
    label_status = np.full(row_count, "UNLABELED", dtype=object)
    annotation_ids = [set() for _ in range(row_count)]
    annotation_labels = [set() for _ in range(row_count)]

    for annotation in annotations:
        start = annotation["start_sec"]
        end = annotation["end_sec"]
        labels = set(annotation["labels"])
        frame_mask = (timestamps >= start) & (timestamps < end)

        if not frame_mask.any():
            continue

        selected_indices = np.flatnonzero(frame_mask)
        for index in selected_indices:
            annotation_ids[index].add(annotation["annotation_id"])
            annotation_labels[index].update(labels)

        if "UNCERTAIN" in labels:
            # Validator prevents overlap with verified behavior/NORMAL intervals.
            label_status[frame_mask] = "UNCERTAIN"
            label_mask[frame_mask] = 0
            for column in LABEL_COLUMNS:
                targets[column][frame_mask] = np.nan
            target_normal[frame_mask] = np.nan
            continue

        if "NORMAL" in labels:
            label_status[frame_mask] = "NORMAL"
            label_mask[frame_mask] = 1
            for column in LABEL_COLUMNS:
                targets[column][frame_mask] = 0.0
            target_normal[frame_mask] = 1.0
            continue

        # Behavior interval: set all behavior classes to negative on first
        # reviewed coverage, then union positive classes across overlaps.
        new_coverage = frame_mask & (label_mask == 0) & (label_status == "UNLABELED")
        for column in LABEL_COLUMNS:
            targets[column][new_coverage] = 0.0

        # A previously uncertain interval cannot silently become labeled.
        # The validator blocks this before the builder runs.
        for label in labels & BEHAVIOR_LABELS:
            targets[LABEL_TO_COLUMN[label]][frame_mask] = 1.0

        label_status[frame_mask] = "BEHAVIOR"
        label_mask[frame_mask] = 1
        target_normal[frame_mask] = 0.0

    for column, values in targets.items():
        result[column] = values
    result["target_normal"] = target_normal
    result["label_mask"] = label_mask
    result["label_status"] = label_status
    result["annotation_ids"] = [
        "|".join(sorted(values)) for values in annotation_ids
    ]
    result["annotation_labels"] = [
        "|".join(sorted(values)) for values in annotation_labels
    ]

    # Each behavior class shares the frame-level review mask: within a
    # verified interval, absence of a class is an explicit negative.
    for mask_column in MASK_COLUMNS:
        result[mask_column] = label_mask

    if "face_valid" in result.columns:
        result["feature_valid"] = (
            pd.to_numeric(result["face_valid"], errors="coerce")
            .fillna(0)
            .astype("int8")
        )
    else:
        result["feature_valid"] = -1  # -1 = not supplied by this extractor version

    result["label_source"] = np.where(
        label_mask == 1,
        "HUMAN_VERIFIED_INTERVAL",
        np.where(label_status == "UNCERTAIN", "HUMAN_UNCERTAIN", "UNLABELED"),
    )
    return result


def build_video_coverage(
    video_id: str,
    df: pd.DataFrame,
    annotations: list[dict[str, Any]],
) -> dict[str, Any]:
    total_frames = len(df)
    labeled_frames = int((df["label_mask"] == 1).sum())
    uncertain_frames = int((df["label_status"] == "UNCERTAIN").sum())
    unlabeled_frames = int((df["label_status"] == "UNLABELED").sum())
    behavior_frames = int((df["label_status"] == "BEHAVIOR").sum())
    normal_frames = int((df["label_status"] == "NORMAL").sum())

    fps = (
        float(pd.to_numeric(df["source_fps"], errors="coerce").dropna().iloc[0])
        if "source_fps" in df.columns
        and pd.to_numeric(df["source_fps"], errors="coerce").notna().any()
        else None
    )
    duration = (
        float(pd.to_numeric(df["source_frame_count"], errors="coerce").dropna().iloc[0]) / fps
        if fps and fps > 0 and "source_frame_count" in df.columns
        and pd.to_numeric(df["source_frame_count"], errors="coerce").notna().any()
        else float(pd.to_numeric(df["timestamp_ms"], errors="coerce").max()) / 1000.0
    )

    label_counts = {
        column: int(pd.to_numeric(df[column], errors="coerce").fillna(0).sum())
        for column in LABEL_COLUMNS
    }
    return {
        "video_id": video_id,
        "source_relative_path": (
            str(df["source_relative_path"].iloc[0])
            if "source_relative_path" in df.columns and len(df)
            else ""
        ),
        "behavior_group_metadata": (
            str(df["behavior_group"].iloc[0])
            if "behavior_group" in df.columns and len(df)
            else ""
        ),
        "sex_metadata": str(df["sex"].iloc[0]) if "sex" in df.columns and len(df) else "",
        "total_frames": total_frames,
        "duration_seconds_est": round(duration, 3),
        "labeled_frames": labeled_frames,
        "normal_frames": normal_frames,
        "behavior_frames": behavior_frames,
        "uncertain_frames": uncertain_frames,
        "unlabeled_frames": unlabeled_frames,
        "label_coverage_percent": round(labeled_frames / total_frames * 100, 2) if total_frames else 0,
        "reviewed_including_uncertain_percent": round(
            (labeled_frames + uncertain_frames) / total_frames * 100, 2
        ) if total_frames else 0,
        **label_counts,
        "annotation_segments": len(annotations),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build FCAJ frame-level supervised labels.")
    parser.add_argument("--feature-dir", type=Path, default=DEFAULT_FEATURE_DIR)
    parser.add_argument("--annotation-dir", type=Path, default=DEFAULT_ANNOTATION_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--limit-videos", type=int, default=0)
    parser.add_argument(
        "--only-annotated",
        action="store_true",
        help="Process only feature CSVs whose video_id has a verified annotation file.",
    )
    parser.add_argument(
        "--allow-validation-warnings",
        action="store_true",
        help="Warnings do not block building; validation errors always block.",
    )
    args = parser.parse_args()

    feature_dir = args.feature_dir.resolve()
    annotation_dir = args.annotation_dir.resolve()
    output_dir = args.output_dir.resolve()

    if not feature_dir.is_dir():
        parser.error(f"Feature directory not found: {feature_dir}")
    if not annotation_dir.is_dir():
        parser.error(f"Annotation directory not found: {annotation_dir}")

    validation = validate_annotation_dataset(annotation_dir, feature_dir)
    validation_path = output_dir / "annotation_validation_report.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    validation_path.write_text(
        json.dumps(validation, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    if validation["error_count"] > 0:
        print("BUILD BLOCKED: annotation validation has errors.")
        print(f"See: {validation_path}")
        for issue in validation["errors"][:20]:
            print(f"[ERROR] {issue['file']} row {issue['row']}: {issue['code']} - {issue['message']}")
        return 2

    if validation["warning_count"] > 0 and not args.allow_validation_warnings:
        print("BUILD BLOCKED: validation warnings need review.")
        print(f"See: {validation_path}")
        for issue in validation["warnings"][:20]:
            print(f"[WARN] {issue['file']} row {issue['row']}: {issue['code']} - {issue['message']}")
        print("If reviewed and acceptable, rerun with --allow-validation-warnings.")
        return 3

    annotations_by_video = read_annotations(annotation_dir)
    feature_files = sorted(feature_dir.rglob("*.csv"))
    if args.only_annotated:
        annotated_ids = set(annotations_by_video)
        selected_files = []
        for candidate in feature_files:
            try:
                preview = pd.read_csv(candidate, usecols=["video_id"], nrows=1)
                candidate_id = Path(str(preview.iloc[0]["video_id"])).name if len(preview) else ""
                if candidate_id in annotated_ids:
                    selected_files.append(candidate)
            except Exception:
                continue
        feature_files = selected_files

    if args.limit_videos > 0:
        feature_files = feature_files[:args.limit_videos]
    if not feature_files:
        parser.error(f"No feature CSV files found under {feature_dir}")

    output_frames: list[pd.DataFrame] = []
    coverage_rows: list[dict[str, Any]] = []
    seen_video_ids: dict[str, Path] = {}
    skipped_files: list[dict[str, str]] = []

    for index, feature_path in enumerate(feature_files, start=1):
        print(f"[{index}/{len(feature_files)}] {feature_path.relative_to(feature_dir)}")
        try:
            frame_df = pd.read_csv(feature_path)
            missing = REQUIRED_FEATURE_COLUMNS - set(frame_df.columns)
            if missing:
                raise ValueError(f"Missing required feature columns: {sorted(missing)}")
            video_id = get_feature_video_id(frame_df, feature_path)

            if video_id in seen_video_ids:
                raise ValueError(
                    f"Duplicate feature video_id {video_id}; also found in {seen_video_ids[video_id]}"
                )
            seen_video_ids[video_id] = feature_path

            timestamps = pd.to_numeric(frame_df["timestamp_ms"], errors="coerce")
            frame_indices = pd.to_numeric(frame_df["frame_index"], errors="coerce")
            if timestamps.isna().any() or frame_indices.isna().any():
                raise ValueError("frame_index/timestamp_ms contains non-numeric values.")
            if timestamps.duplicated().any() or frame_indices.duplicated().any():
                raise ValueError("Duplicate frame_index or timestamp_ms.")
            if not timestamps.is_monotonic_increasing:
                raise ValueError("timestamp_ms is not monotonic increasing.")
            if not frame_indices.is_monotonic_increasing:
                raise ValueError("frame_index is not monotonic increasing.")

            annotations = annotations_by_video.get(video_id, [])
            labeled_df = assign_interval_labels(frame_df, annotations)
            output_frames.append(labeled_df)
            coverage_rows.append(build_video_coverage(video_id, labeled_df, annotations))

        except Exception as exc:
            skipped_files.append({
                "feature_csv": str(feature_path),
                "error": f"{type(exc).__name__}: {exc}",
            })
            print(f"  ERROR: {type(exc).__name__}: {exc}")

    if skipped_files:
        print(f"BUILD FAILED: {len(skipped_files)} feature file(s) failed validation.")
        for item in skipped_files[:20]:
            print(f"- {item['feature_csv']}: {item['error']}")
        return 4

    master = pd.concat(output_frames, ignore_index=True, sort=False)
    output_dir.mkdir(parents=True, exist_ok=True)

    master_path = output_dir / "frame_level_master.csv"
    coverage_path = output_dir / "video_coverage.csv"
    distribution_path = output_dir / "label_distribution.csv"
    report_path = output_dir / "dataset_build_report.json"

    master.to_csv(master_path, index=False, encoding="utf-8-sig")
    coverage_df = pd.DataFrame(coverage_rows)
    coverage_df.to_csv(coverage_path, index=False, encoding="utf-8-sig")

    distribution_rows = []
    for column in LABEL_COLUMNS:
        positive = int(pd.to_numeric(master[column], errors="coerce").fillna(0).sum())
        distribution_rows.append({
            "target": column,
            "positive_frames": positive,
            "positive_percent_of_all_frames": round(positive / len(master) * 100, 4) if len(master) else 0,
            "positive_percent_of_labeled_frames": round(
                positive / max(int(master["label_mask"].sum()), 1) * 100, 4
            ),
        })
    distribution_df = pd.DataFrame(distribution_rows)
    distribution_df.to_csv(distribution_path, index=False, encoding="utf-8-sig")

    report = {
        "feature_dir": str(feature_dir),
        "annotation_dir": str(annotation_dir),
        "output_dir": str(output_dir),
        "feature_csv_count": len(feature_files),
        "annotated_video_count": len(annotations_by_video),
        "built_video_count": len(coverage_rows),
        "total_frames": len(master),
        "labeled_frames": int(master["label_mask"].sum()),
        "uncertain_frames": int((master["label_status"] == "UNCERTAIN").sum()),
        "unlabeled_frames": int((master["label_status"] == "UNLABELED").sum()),
        "normal_frames": int((master["label_status"] == "NORMAL").sum()),
        "behavior_frames": int((master["label_status"] == "BEHAVIOR").sum()),
        "label_coverage_percent": round(
            int(master["label_mask"].sum()) / max(len(master), 1) * 100, 2
        ),
        "label_distribution": distribution_rows,
        "outputs": {
            "master_csv": str(master_path),
            "video_coverage_csv": str(coverage_path),
            "label_distribution_csv": str(distribution_path),
            "validation_report_json": str(validation_path),
        },
        "important_notes": [
            "Source folder behavior_group is metadata, not a frame-level label.",
            "Intervals are mapped with start_sec <= timestamp_sec < end_sec.",
            "Uncertain and unannotated frames have label_mask=0 and blank targets.",
            "Feature validity is separate from label validity.",
            "Behavior intervals are multi-label; overlapping behavior intervals are unioned.",
        ],
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n" + "=" * 72)
    print("FCAJ FRAME-LEVEL DATASET BUILD COMPLETE")
    print(f"Feature CSVs      : {len(feature_files)}")
    print(f"Videos built      : {len(coverage_rows)}")
    print(f"Total frames      : {len(master):,}")
    print(f"Labeled frames    : {report['labeled_frames']:,}")
    print(f"Uncertain frames  : {report['uncertain_frames']:,}")
    print(f"Unlabeled frames  : {report['unlabeled_frames']:,}")
    print(f"Label coverage    : {report['label_coverage_percent']:.2f}%")
    print(f"Master CSV        : {master_path}")
    print(f"Build report      : {report_path}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
