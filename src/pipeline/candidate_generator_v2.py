"""FCAJ Candidate Generator V2.

Generates heuristic REVIEW candidates from temporal feature patterns.
Candidates are NOT ground-truth labels, diagnoses, or calibrated probabilities.

Run from FCAJ project root:
    python src/pipeline/candidate_generator_v2.py --only-annotated
    python src/pipeline/candidate_generator_v2.py

The first command is the recommended four-video pilot. The second scans all
feature CSVs recursively after the pilot has been inspected.

Design:
- Recall-oriented per-video adaptive thresholds for EAR and MAR, intended to
  populate a human-review queue rather than make final classifications.
- Raw head-pose temporal deviations are used when the neutral reference is
  unverified. Absolute raw camera angles are never treated as neutral direction.
- Gaze is audited but not used as a detector input in V2 because current raw
  iris ratios contain out-of-range values and are not calibrated gaze angles.
- Invalid feature frames split candidate runs; short valid gaps may be merged.
- Source folder category is metadata only, never a frame label.
"""

from __future__ import annotations

import argparse
import sys
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.pipeline.feature_quality_analyzer import summarize_file

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / "data" / "processed" / "features" / "nitymed_full"
DEFAULT_ANNOTATIONS = ROOT / "data" / "labels" / "nitymed" / "verified"
DEFAULT_OUTPUT = ROOT / "data" / "labels" / "nitymed" / "candidates_v2"

CANDIDATE_COLUMNS = [
    "candidate_id", "video_id", "source_relative_path", "candidate_type",
    "start_sec", "end_sec", "duration_sec", "start_frame", "end_frame",
    "signal_name", "signal_basis", "threshold_used", "peak_value",
    "baseline_value", "evidence_strength", "review_priority", "valid_signal_pct",
    "reference_verified", "review_status", "review_label", "notes",
]

def as_numeric(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series(np.nan, index=df.index, dtype=float)
    return pd.to_numeric(df[col], errors="coerce")

def robust_mad(values: np.ndarray) -> float:
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return float("nan")
    med = float(np.median(values))
    return float(np.median(np.abs(values - med)))

def nominal_step_seconds(times: np.ndarray) -> float:
    dt = np.diff(times)
    dt = dt[np.isfinite(dt) & (dt > 0)]
    return float(np.median(dt)) if len(dt) else 0.04

def smooth_series(values: pd.Series, window_frames: int = 5) -> pd.Series:
    window = max(1, int(window_frames))
    return values.rolling(window=window, center=True, min_periods=1).median()

def get_runs(
    active: np.ndarray,
    valid: np.ndarray,
    times: np.ndarray,
    nominal_dt: float,
    gap_tolerance: float,
    min_duration: float,
) -> list[tuple[int, int, float]]:
    """Return contiguous active runs; never bridge invalid feature rows."""
    runs: list[tuple[int, int, float]] = []
    start = None
    last_active = None

    def flush():
        nonlocal start, last_active
        if start is not None and last_active is not None:
            duration = float(times[last_active] - times[start] + nominal_dt)
            if duration >= min_duration:
                runs.append((start, last_active, duration))
        start = None
        last_active = None

    for i in range(len(active)):
        if not valid[i] or not np.isfinite(times[i]):
            flush()
            continue
        if active[i]:
            if start is None:
                start = i
                last_active = i
            else:
                delta = float(times[i] - times[last_active])
                # All intervening rows are valid because invalid rows flush above.
                if delta <= gap_tolerance + nominal_dt + 1e-9:
                    last_active = i
                else:
                    flush()
                    start = i
                    last_active = i
    flush()
    return runs

def threshold_ear(values: pd.Series, valid: np.ndarray) -> tuple[float | None, dict[str, float]]:
    x = values.to_numpy(dtype=float)[valid]
    x = x[np.isfinite(x)]
    if len(x) < 30:
        return None, {"valid_samples": float(len(x))}
    med = float(np.median(x))
    mad = robust_mad(x)
    q25 = float(np.quantile(x, 0.25))
    # Recall-oriented exploratory threshold for a review queue.
    # It intentionally favors finding possible closures over making a final decision.
    threshold = max(0.04, min(q25, med - 1.0 * mad))
    return threshold, {
        "valid_samples": float(len(x)), "median": med, "mad": mad, "q25": q25,
    }

def threshold_mar(values: pd.Series, valid: np.ndarray) -> tuple[float | None, dict[str, float]]:
    x = values.to_numpy(dtype=float)[valid]
    x = x[np.isfinite(x)]
    if len(x) < 30:
        return None, {"valid_samples": float(len(x))}
    med = float(np.median(x))
    mad = robust_mad(x)
    q60 = float(np.quantile(x, 0.60))
    # Broad review threshold: favor candidate recall; speech and other mouth
    # motion may also be proposed and must be rejected/confirmed by a reviewer.
    threshold = max(0.20, med + 0.75 * mad, q60)
    return threshold, {
        "valid_samples": float(len(x)), "median": med, "mad": mad, "q60": q60,
    }

def pose_deviation(
    values: pd.Series,
    valid: np.ndarray,
    nominal_dt: float,
    threshold_floor_deg: float,
) -> tuple[np.ndarray, float | None, dict[str, float]]:
    """Deviation from the video's typical pose, not a verified neutral direction."""
    s = values.copy()
    s.loc[~valid] = np.nan
    smoothed = smooth_series(s, 5)
    baseline = float(smoothed.median())
    residual = smoothed - baseline
    abs_residual = residual.abs().to_numpy(dtype=float)
    usable = abs_residual[valid & np.isfinite(abs_residual)]
    if len(usable) < 30:
        return residual.to_numpy(dtype=float), None, {"valid_samples": float(len(usable))}
    q60 = float(np.quantile(usable, 0.60))
    med = float(np.median(usable))
    threshold = max(float(threshold_floor_deg), q60)
    return residual.to_numpy(dtype=float), threshold, {
        "valid_samples": float(len(usable)),
        "typical_pose_median_deg": baseline,
        "abs_residual_median": med,
        "abs_residual_q60": q60,
    }

def candidate_rows_for_signal(
    *,
    df: pd.DataFrame,
    video_id: str,
    source_path: str,
    candidate_type: str,
    signal_name: str,
    signal_basis: str,
    values: np.ndarray,
    valid: np.ndarray,
    active: np.ndarray,
    threshold: float,
    baseline: float | None,
    nominal_dt: float,
    min_duration: float,
    gap_tolerance: float,
    reference_verified: bool,
) -> list[dict[str, Any]]:
    times = as_numeric(df, "timestamp_ms").to_numpy(dtype=float) / 1000.0
    frames = as_numeric(df, "frame_index").to_numpy(dtype=float)
    runs = get_runs(
        active=active,
        valid=valid,
        times=times,
        nominal_dt=nominal_dt,
        gap_tolerance=gap_tolerance,
        min_duration=min_duration,
    )
    output = []
    for first, last, duration in runs:
        segment = values[first:last + 1]
        finite = segment[np.isfinite(segment)]
        if len(finite) == 0:
            continue
        peak = float(np.min(finite) if candidate_type == "EYE_CLOSURE_REVIEW"
                     else np.max(np.abs(finite)) if "HEAD_" in candidate_type
                     else np.max(finite))
        if candidate_type == "EYE_CLOSURE_REVIEW":
            strength = float(threshold / max(peak, 1e-6))
        else:
            strength = float(peak / max(threshold, 1e-6))
        face_pct = float(np.mean(valid[first:last + 1]) * 100)
        start_sec = float(times[first])
        end_sec = float(times[last] + nominal_dt)
        start_frame = int(frames[first]) if np.isfinite(frames[first]) else first + 1
        end_frame = int(frames[last]) if np.isfinite(frames[last]) else last + 1
        candidate_id = (
            f"{Path(video_id).stem}_{candidate_type}_{start_sec:.3f}".replace(".", "p")
        )
        review_priority = "P1_REVIEW_FIRST" if strength >= 1.5 else "P2_STANDARD_REVIEW"
        output.append({
            "candidate_id": candidate_id,
            "video_id": video_id,
            "source_relative_path": source_path,
            "candidate_type": candidate_type,
            "start_sec": round(start_sec, 3),
            "end_sec": round(end_sec, 3),
            "duration_sec": round(duration, 3),
            "start_frame": start_frame,
            "end_frame": end_frame,
            "signal_name": signal_name,
            "signal_basis": signal_basis,
            "threshold_used": round(float(threshold), 6),
            "peak_value": round(peak, 6),
            "baseline_value": round(float(baseline), 6) if baseline is not None and np.isfinite(baseline) else "",
            "evidence_strength": round(strength, 3),
            "review_priority": review_priority,
            "valid_signal_pct": round(face_pct, 2),
            "reference_verified": int(reference_verified),
            "review_status": "UNREVIEWED",
            "review_label": "",
            "notes": "Heuristic candidate only. Inspect source video; not a verified label or diagnosis.",
        })
    return output

def process_video(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    df = pd.read_csv(path)
    if df.empty:
        raise ValueError("Feature CSV is empty.")
    missing = {"frame_index", "timestamp_ms", "face_valid"} - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    quality, _ = summarize_file(path)
    if quality.get("status") == "ERROR":
        raise ValueError("Feature timeline failed quality checks.")

    video_id = (
        Path(str(df["video_id"].iloc[0])).name
        if "video_id" in df.columns else path.stem + ".mp4"
    )
    source_path = (
        str(df["source_relative_path"].iloc[0])
        if "source_relative_path" in df.columns else ""
    )
    times = as_numeric(df, "timestamp_ms").to_numpy(dtype=float) / 1000.0
    dt = nominal_step_seconds(times)
    if not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
        raise ValueError("Invalid/non-increasing timestamp sequence.")

    face_valid = as_numeric(df, "face_valid").eq(1).to_numpy()
    ear = as_numeric(df, "ear")
    mar = as_numeric(df, "mar")
    ear_values = ear.to_numpy(dtype=float)
    mar_values = mar.to_numpy(dtype=float)

    ear_valid = face_valid & np.isfinite(ear_values) & (ear_values >= 0) & (ear_values <= 1.5)
    mar_valid = face_valid & np.isfinite(mar_values) & (mar_values >= 0) & (mar_values <= 3.0)

    candidates: list[dict[str, Any]] = []
    thresholds: dict[str, Any] = {}

    # EAR: short median smoothing, per-video robust lower-tail threshold.
    ear_threshold, ear_stats = threshold_ear(ear, ear_valid)
    thresholds["ear"] = {"threshold": ear_threshold, **ear_stats}
    if ear_threshold is not None:
        ear_smoothed = smooth_series(ear.where(ear_valid), 5).to_numpy(dtype=float)
        active = ear_valid & np.isfinite(ear_smoothed) & (ear_smoothed < ear_threshold)
        candidates += candidate_rows_for_signal(
            df=df, video_id=video_id, source_path=source_path,
            candidate_type="EYE_CLOSURE_REVIEW", signal_name="ear",
            signal_basis="per_video_adaptive_low_EAR",
            values=ear_smoothed, valid=ear_valid, active=active,
            threshold=ear_threshold, baseline=float(np.median(ear_values[ear_valid])),
            nominal_dt=dt, min_duration=0.16, gap_tolerance=0.08,
            reference_verified=False,
        )

    # MAR: per-video upper-tail threshold. Candidate intervals remain suggestions.
    mar_threshold, mar_stats = threshold_mar(mar, mar_valid)
    thresholds["mar"] = {"threshold": mar_threshold, **mar_stats}
    if mar_threshold is not None:
        mar_smoothed = smooth_series(mar.where(mar_valid), 5).to_numpy(dtype=float)
        active = mar_valid & np.isfinite(mar_smoothed) & (mar_smoothed > mar_threshold)
        candidates += candidate_rows_for_signal(
            df=df, video_id=video_id, source_path=source_path,
            candidate_type="YAWNING_REVIEW", signal_name="mar",
            signal_basis="per_video_adaptive_high_MAR",
            values=mar_smoothed, valid=mar_valid, active=active,
            threshold=mar_threshold, baseline=float(np.median(mar_values[mar_valid])),
            nominal_dt=dt, min_duration=0.40, gap_tolerance=0.12,
            reference_verified=False,
        )

    # Head pose: use raw camera-coordinate angles and local temporal deviations.
    # A constant camera mounting offset is removed by local median detrending.
    verified_values = as_numeric(df, "reference_verified")
    reference_verified = bool(
        len(verified_values) > 0 and verified_values.notna().all()
        and verified_values.eq(1).all()
    )
    pose_flag_col = "rotation_valid" if "rotation_valid" in df.columns else "pose_valid"
    pose_valid = as_numeric(df, pose_flag_col).eq(1).to_numpy() & face_valid

    pose_sources = []
    if "pitch_raw_deg" in df.columns:
        pose_sources.append(("pitch_raw_deg", "HEAD_NOD_REVIEW", 0.35, 6.0))
    elif reference_verified and "pitch_deg" in df.columns:
        pose_sources.append(("pitch_deg", "HEAD_NOD_REVIEW", 0.35, 8.0))
    if "yaw_raw_deg" in df.columns:
        pose_sources.append(("yaw_raw_deg", "HEAD_TURN_REVIEW", 0.35, 8.0))
    elif reference_verified and "yaw_deg" in df.columns:
        pose_sources.append(("yaw_deg", "HEAD_TURN_REVIEW", 0.35, 10.0))

    for column, candidate_type, min_duration, floor in pose_sources:
        raw_values = as_numeric(df, column)
        residual, pose_threshold, pose_stats = pose_deviation(
            raw_values, pose_valid, dt, threshold_floor_deg=floor
        )
        thresholds[column] = {"threshold_degrees": pose_threshold, **pose_stats}
        if pose_threshold is None:
            continue
        valid_residual = pose_valid & np.isfinite(residual)
        active = valid_residual & (np.abs(residual) > pose_threshold)
        candidates += candidate_rows_for_signal(
            df=df, video_id=video_id, source_path=source_path,
            candidate_type=candidate_type, signal_name=column,
            signal_basis=(
                "raw_camera_pose_local_temporal_deviation"
                if column.endswith("_raw_deg")
                else "verified_relative_pose_temporal_deviation"
            ),
            values=residual, valid=valid_residual, active=active,
            threshold=pose_threshold, baseline=0.0,
            nominal_dt=dt, min_duration=min_duration, gap_tolerance=0.12,
            reference_verified=reference_verified,
        )

    # Candidate review metrics; no classifier probability is claimed.
    report = {
        "video_id": video_id,
        "feature_csv": str(path),
        "frames": int(len(df)),
        "duration_seconds": round(float(times[-1] - times[0] + dt), 3),
        "nominal_frame_step_ms": round(dt * 1000, 3),
        "face_valid_pct": quality.get("face_valid_pct"),
        "gaze_outside_0_1_count": quality.get("gaze_outside_0_1_count"),
        "head_pose_reference_verified": reference_verified,
        "thresholds": thresholds,
        "candidate_count": len(candidates),
        "candidate_counts_by_type": {
            kind: sum(c["candidate_type"] == kind for c in candidates)
            for kind in [
                "YAWNING_REVIEW", "EYE_CLOSURE_REVIEW",
                "HEAD_NOD_REVIEW", "HEAD_TURN_REVIEW",
            ]
        },
        "warning": (
            "Candidate segments are heuristic review suggestions, not ground-truth labels, "
            "clinical diagnoses, or calibrated probabilities."
        ),
    }
    return report, candidates

def load_annotation_index(annotation_dir: Path) -> dict[str, list[dict[str, Any]]]:
    index: dict[str, list[dict[str, Any]]] = {}
    if not annotation_dir.is_dir():
        return index
    for path in annotation_dir.glob("*_verified.csv"):
        try:
            df = pd.read_csv(path)
            for _, row in df.iterrows():
                video_id = Path(str(row.get("video_id", ""))).name
                index.setdefault(video_id, []).append({
                    "start": float(row["start_sec"]),
                    "end": float(row["end_sec"]),
                    "labels": [x.strip().upper() for x in str(row["labels"]).split("|")],
                })
        except Exception:
            continue
    return index

def evaluate_against_verified(
    candidates: list[dict[str, Any]],
    annotations: dict[str, list[dict[str, Any]]],
) -> pd.DataFrame:
    """Exploratory interval coverage on reviewed videos; not model precision/recall."""
    type_map = {
        "YAWNING": "YAWNING_REVIEW",
        "EYE_CLOSURE": "EYE_CLOSURE_REVIEW",
        "HEAD_NOD": "HEAD_NOD_REVIEW",
        "HEAD_TURN": "HEAD_TURN_REVIEW",
    }
    rows = []
    by_video_type: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for c in candidates:
        by_video_type.setdefault((c["video_id"], c["candidate_type"]), []).append(c)

    for video_id, segments in annotations.items():
        for ann_index, ann in enumerate(segments, start=1):
            if "NORMAL" in ann["labels"] or "UNCERTAIN" in ann["labels"]:
                continue
            for label in ann["labels"]:
                candidate_type = type_map.get(label)
                if not candidate_type:
                    continue
                matched = by_video_type.get((video_id, candidate_type), [])
                gt_duration = max(ann["end"] - ann["start"], 1e-9)
                overlap = 0.0
                overlaps = 0
                for c in matched:
                    intersection = max(
                        0.0,
                        min(ann["end"], c["end_sec"]) - max(ann["start"], c["start_sec"]),
                    )
                    if intersection > 0:
                        overlap += intersection
                        overlaps += 1
                covered = min(overlap, gt_duration)
                rows.append({
                    "video_id": video_id,
                    "annotation_index": ann_index,
                    "ground_truth_label": label,
                    "ground_truth_start_sec": ann["start"],
                    "ground_truth_end_sec": ann["end"],
                    "candidate_type": candidate_type,
                    "overlapping_candidate_count": overlaps,
                    "ground_truth_coverage_pct": round(covered / gt_duration * 100, 2),
                    "interpretation": "Exploratory candidate coverage only; not model recall.",
                })
    return pd.DataFrame(rows)



def build_review_queue(
    candidates: list[dict[str, Any]],
    merge_gap_seconds: float = 0.20,
) -> pd.DataFrame:
    """Merge overlapping/nearby evidence events into compact review clips."""
    columns = [
        "review_segment_id", "video_id", "start_sec", "end_sec", "duration_sec",
        "suggested_types", "evidence_count", "candidate_ids", "review_priority",
        "review_status", "review_label",
        "notes",
    ]
    if not candidates:
        return pd.DataFrame(columns=columns)

    ordered = sorted(candidates, key=lambda c: (c["video_id"], c["start_sec"], c["end_sec"]))
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    for candidate in ordered:
        if not current:
            current = [candidate]
            continue
        same_video = candidate["video_id"] == current[-1]["video_id"]
        current_end = max(item["end_sec"] for item in current)
        if same_video and candidate["start_sec"] <= current_end + merge_gap_seconds:
            current.append(candidate)
        else:
            groups.append(current)
            current = [candidate]
    if current:
        groups.append(current)

    rows = []
    for index, group in enumerate(groups, start=1):
        video_id = group[0]["video_id"]
        start = min(item["start_sec"] for item in group)
        end = max(item["end_sec"] for item in group)
        types = sorted(set(item["candidate_type"] for item in group))
        priorities = {item["review_priority"] for item in group}
        priority = "P1_REVIEW_FIRST" if "P1_REVIEW_FIRST" in priorities else "P2_STANDARD_REVIEW"
        rows.append({
            "review_segment_id": f"{Path(video_id).stem}_REVIEW_{index:04d}",
            "video_id": video_id,
            "start_sec": round(start, 3),
            "end_sec": round(end, 3),
            "duration_sec": round(end - start, 3),
            "suggested_types": "|".join(types),
            "evidence_count": len(group),
            "candidate_ids": "|".join(item["candidate_id"] for item in group),
            "review_priority": priority,
            "review_status": "UNREVIEWED",
            "review_label": "",
            "notes": (
                "Merged review clip. Suggested types are feature evidence only; "
                "confirm actual behavior from the source video."
            ),
        })
    return pd.DataFrame(rows, columns=columns)


def evaluate_candidates_on_verified_normal(
    candidates: list[dict[str, Any]],
    annotations: dict[str, list[dict[str, Any]]],
) -> pd.DataFrame:
    """Flag candidates overlapping human-reviewed NORMAL intervals for QA."""
    rows = []
    normal_by_video: dict[str, list[tuple[float, float]]] = {}
    for video_id, segments in annotations.items():
        normal_by_video[video_id] = [
            (seg["start"], seg["end"])
            for seg in segments
            if seg["labels"] == ["NORMAL"]
        ]
    for candidate in candidates:
        duration = max(candidate["end_sec"] - candidate["start_sec"], 1e-9)
        overlaps = []
        total_overlap = 0.0
        for start, end in normal_by_video.get(candidate["video_id"], []):
            intersection = max(
                0.0,
                min(candidate["end_sec"], end) - max(candidate["start_sec"], start),
            )
            if intersection > 0:
                overlaps.append((start, end, intersection))
                total_overlap += intersection
        rows.append({
            "candidate_id": candidate["candidate_id"],
            "video_id": candidate["video_id"],
            "candidate_type": candidate["candidate_type"],
            "start_sec": candidate["start_sec"],
            "end_sec": candidate["end_sec"],
            "normal_overlap_count": len(overlaps),
            "normal_overlap_seconds": round(min(total_overlap, duration), 3),
            "candidate_duration_seconds": round(duration, 3),
            "candidate_percent_overlapping_verified_normal": round(
                min(total_overlap, duration) / duration * 100, 2
            ),
            "interpretation": (
                "QA conflict indicator only. Recheck annotation boundaries and candidate signal; "
                "do not automatically delete or relabel."
            ),
        })
    return pd.DataFrame(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="FCAJ adaptive temporal candidate generator V2.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--annotation-dir", type=Path, default=DEFAULT_ANNOTATIONS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--only-annotated", action="store_true")
    parser.add_argument("--limit-videos", type=int, default=0)
    args = parser.parse_args()

    input_dir = args.input_dir.resolve()
    annotation_dir = args.annotation_dir.resolve()
    if not input_dir.is_dir():
        parser.error(f"Feature directory not found: {input_dir}")

    files = sorted(p for p in input_dir.rglob("*.csv") if "report" not in p.name.lower())
    annotation_index = load_annotation_index(annotation_dir)
    if args.only_annotated:
        annotated_ids = set(annotation_index)
        selected = []
        for path in files:
            try:
                preview = pd.read_csv(path, usecols=["video_id"], nrows=1)
                vid = Path(str(preview.iloc[0]["video_id"])).name if len(preview) else path.stem + ".mp4"
                if vid in annotated_ids:
                    selected.append(path)
            except Exception:
                continue
        files = selected
    if args.limit_videos > 0:
        files = files[:args.limit_videos]
    if not files:
        parser.error("No feature CSVs selected.")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    reports, candidates, failures = [], [], []

    for i, path in enumerate(files, 1):
        try:
            report, rows = process_video(path)
            reports.append(report)
            candidates.extend(rows)
            print(
                f"[{i}/{len(files)}] {report['video_id']}: "
                f"{report['candidate_count']} candidates "
                f"(face={report['face_valid_pct']}%)"
            )
        except Exception as exc:
            failures.append({
                "feature_csv": str(path),
                "error": f"{type(exc).__name__}: {exc}",
            })
            print(f"[{i}/{len(files)}] FAILED {path.name}: {exc}")

    candidates.sort(key=lambda x: (x["video_id"], x["start_sec"], x["candidate_type"]))
    candidate_df = pd.DataFrame(candidates, columns=CANDIDATE_COLUMNS)
    candidate_df.to_csv(
        output_dir / "candidate_segments.csv", index=False, encoding="utf-8-sig"
    )
    review_queue = build_review_queue(candidates)
    review_queue.to_csv(
        output_dir / "candidate_review_queue.csv",
        index=False, encoding="utf-8-sig"
    )
    (output_dir / "candidate_report.json").write_text(
        json.dumps({
            "feature_dir": str(input_dir),
            "videos_selected": len(files),
            "videos_processed": len(reports),
            "failure_count": len(failures),
            "candidate_count": len(candidates),
            "merged_review_segment_count": int(len(review_queue)),
            "candidate_counts_by_type": {
                kind: sum(c["candidate_type"] == kind for c in candidates)
                for kind in [
                    "YAWNING_REVIEW", "EYE_CLOSURE_REVIEW",
                    "HEAD_NOD_REVIEW", "HEAD_TURN_REVIEW",
                ]
            },
            "video_reports": reports,
            "failures": failures,
            "important_notes": [
                "Candidates are review suggestions only, never automatic ground-truth labels.",
                "Gaze is quality-audited but not used as a detector signal in V2.",
                "Head pose uses temporal angular deviations; unverified neutral reference is not trusted.",
                "Source folder category is metadata, not a frame-level target.",
                "Thresholds are exploratory per-video statistics and require human review.",
            ],
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    coverage = evaluate_against_verified(candidates, annotation_index)
    coverage.to_csv(
        output_dir / "candidate_reference_coverage.csv",
        index=False, encoding="utf-8-sig"
    )
    normal_overlap = evaluate_candidates_on_verified_normal(candidates, annotation_index)
    normal_overlap.to_csv(
        output_dir / "candidate_normal_overlap.csv",
        index=False, encoding="utf-8-sig"
    )

    print("\n" + "=" * 72)
    print("FCAJ CANDIDATE GENERATOR V2 COMPLETE")
    print(f"Videos selected   : {len(files)}")
    print(f"Videos processed  : {len(reports)}")
    print(f"Failures          : {len(failures)}")
    print(f"Candidates        : {len(candidates)}")
    print(f"Output            : {output_dir}")
    print("=" * 72)
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
