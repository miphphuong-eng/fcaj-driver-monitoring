"""FCAJ Feature Quality Analyzer.

Read-only quality audit for per-video feature CSVs.
It never clips, imputes, edits, or deletes feature values.

Run from the FCAJ project root:
    python src/pipeline/feature_quality_analyzer.py

Pilot:
    python src/pipeline/feature_quality_analyzer.py --only-annotated

Outputs:
    data/metadata/feature_quality_v2/feature_quality_report.json
    data/metadata/feature_quality_v2/feature_quality_report.csv
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / "data" / "processed" / "features" / "nitymed_full"
DEFAULT_ANNOTATIONS = ROOT / "data" / "labels" / "nitymed" / "verified"
DEFAULT_OUTPUT = ROOT / "data" / "metadata" / "feature_quality_v2"

CORE_COLUMNS = {"frame_index", "timestamp_ms", "face_valid", "ear", "mar"}
OPTIONAL_COLUMNS = {
    "gaze_valid", "gaze_x_raw", "gaze_y_raw",
    "rotation_valid", "pose_valid",
    "pitch_raw_deg", "yaw_raw_deg", "roll_raw_deg",
    "pitch_deg", "yaw_deg", "roll_deg",
    "reference_verified", "reference_type",
}

def numeric(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series(np.nan, index=df.index, dtype=float)
    return pd.to_numeric(df[column], errors="coerce")

def flag_rate(df: pd.DataFrame, column: str) -> float | None:
    if column not in df.columns or len(df) == 0:
        return None
    values = numeric(df, column)
    return float(values.eq(1).mean() * 100)

def summarize_file(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    df = pd.read_csv(path)
    video_id = (
        str(df["video_id"].iloc[0])
        if "video_id" in df.columns and len(df)
        else path.stem + ".mp4"
    )
    row: dict[str, Any] = {
        "video_id": Path(video_id).name,
        "feature_csv": str(path),
        "rows": int(len(df)),
        "status": "PASS",
    }

    missing_core = sorted(CORE_COLUMNS - set(df.columns))
    row["missing_core_columns"] = "|".join(missing_core)
    if missing_core:
        row["status"] = "ERROR"
        issues.append({
            "video_id": row["video_id"], "severity": "ERROR",
            "code": "MISSING_CORE_COLUMNS",
            "message": f"Missing required columns: {missing_core}",
        })
        return row, issues

    if df.empty:
        row["status"] = "ERROR"
        issues.append({
            "video_id": row["video_id"], "severity": "ERROR",
            "code": "EMPTY_FEATURE_FILE", "message": "Feature CSV has no rows.",
        })
        return row, issues

    frame = numeric(df, "frame_index")
    timestamp = numeric(df, "timestamp_ms")
    face = numeric(df, "face_valid")
    ear = numeric(df, "ear")
    mar = numeric(df, "mar")

    row["frame_index_missing"] = int(frame.isna().sum())
    row["timestamp_missing"] = int(timestamp.isna().sum())
    row["timestamp_monotonic"] = bool(timestamp.notna().all() and timestamp.diff().dropna().gt(0).all())
    row["duplicate_frame_index_count"] = int(frame.duplicated().sum())
    row["duplicate_timestamp_count"] = int(timestamp.duplicated().sum())

    dt = timestamp.diff().dropna()
    positive_dt = dt[dt > 0]
    nominal_dt = float(positive_dt.median()) if len(positive_dt) else None
    row["nominal_frame_step_ms"] = round(nominal_dt, 3) if nominal_dt else None
    row["timestamp_gap_count"] = int((dt > 1.5 * nominal_dt).sum()) if nominal_dt else None
    row["maximum_timestamp_gap_ms"] = round(float(dt.max()), 3) if len(dt) else None

    face_valid = face.eq(1)
    ear_valid = face_valid & ear.notna() & ear.between(0, 1.5)
    mar_valid = face_valid & mar.notna() & mar.between(0, 3.0)

    row["face_valid_pct"] = round(float(face_valid.mean() * 100), 2)
    row["ear_valid_pct_of_all_frames"] = round(float(ear_valid.mean() * 100), 2)
    row["mar_valid_pct_of_all_frames"] = round(float(mar_valid.mean() * 100), 2)
    row["ear_missing_or_invalid_count"] = int((~ear_valid).sum())
    row["mar_missing_or_invalid_count"] = int((~mar_valid).sum())
    row["ear_outside_broad_range_count"] = int((ear.notna() & ~ear.between(0, 1.5)).sum())
    row["mar_outside_broad_range_count"] = int((mar.notna() & ~mar.between(0, 3.0)).sum())

    gaze_valid_flag = numeric(df, "gaze_valid").eq(1)
    gx = numeric(df, "gaze_x_raw")
    gy = numeric(df, "gaze_y_raw")
    gaze_pair_finite = gx.notna() & gy.notna()
    gaze_outside_unit = gaze_pair_finite & (
        ~gx.between(0, 1) | ~gy.between(0, 1)
    )
    row["gaze_valid_pct"] = round(float(gaze_valid_flag.mean() * 100), 2) if "gaze_valid" in df else None
    row["gaze_pair_finite_count"] = int(gaze_pair_finite.sum())
    row["gaze_outside_0_1_count"] = int(gaze_outside_unit.sum())
    row["gaze_outside_0_1_pct_of_finite"] = (
        round(float(gaze_outside_unit.sum() / max(int(gaze_pair_finite.sum()), 1) * 100), 2)
        if "gaze_x_raw" in df and "gaze_y_raw" in df else None
    )

    rotation_flag = numeric(df, "rotation_valid").eq(1)
    pose_flag = numeric(df, "pose_valid").eq(1)
    raw_pose_available = all(c in df.columns for c in ["pitch_raw_deg", "yaw_raw_deg"])
    relative_pose_available = all(c in df.columns for c in ["pitch_deg", "yaw_deg"])
    row["rotation_valid_pct"] = round(float(rotation_flag.mean() * 100), 2) if "rotation_valid" in df else None
    row["pose_valid_pct"] = round(float(pose_flag.mean() * 100), 2) if "pose_valid" in df else None
    row["raw_pose_columns_available"] = raw_pose_available
    row["relative_pose_columns_available"] = relative_pose_available

    if "reference_verified" in df.columns:
        verified = numeric(df, "reference_verified").eq(1)
        row["reference_verified_pct"] = round(float(verified.mean() * 100), 2)
    else:
        row["reference_verified_pct"] = None

    if "reference_type" in df.columns:
        refs = sorted(set(df["reference_type"].dropna().astype(str)))
        row["reference_types"] = "|".join(refs)
    else:
        row["reference_types"] = ""

    # Broad engineering sanity ranges, not physiological or diagnostic limits.
    for column in ["pitch_raw_deg", "yaw_raw_deg", "roll_raw_deg",
                   "pitch_deg", "yaw_deg", "roll_deg"]:
        if column in df.columns:
            values = numeric(df, column)
            row[f"{column}_missing_count"] = int(values.isna().sum())
            row[f"{column}_outside_180_count"] = int(
                (values.notna() & ~values.between(-180, 180)).sum()
            )

    fatal_timeline = (
        row["frame_index_missing"] > 0
        or row["timestamp_missing"] > 0
        or not row["timestamp_monotonic"]
        or row["duplicate_frame_index_count"] > 0
        or row["duplicate_timestamp_count"] > 0
    )
    if fatal_timeline:
        row["status"] = "ERROR"
        issues.append({
            "video_id": row["video_id"], "severity": "ERROR",
            "code": "INVALID_TIMELINE",
            "message": "Frame index/timestamp has missing, duplicate, or non-increasing values.",
        })

    if row["face_valid_pct"] < 95:
        issues.append({
            "video_id": row["video_id"], "severity": "WARNING",
            "code": "LOW_FACE_VALID_RATE",
            "message": f"Face-valid rate is {row['face_valid_pct']}%; inspect affected intervals.",
        })
    if row["gaze_outside_0_1_count"] > 0:
        issues.append({
            "video_id": row["video_id"], "severity": "WARNING",
            "code": "GAZE_OUTSIDE_EXPECTED_RATIO",
            "message": (
                f"{row['gaze_outside_0_1_count']} finite gaze pairs are outside [0,1]. "
                "Values are preserved; do not clip or treat them as calibrated gaze."
            ),
        })
    if row["reference_verified_pct"] is not None and row["reference_verified_pct"] < 100:
        issues.append({
            "video_id": row["video_id"], "severity": "WARNING",
            "code": "HEAD_POSE_REFERENCE_UNVERIFIED",
            "message": (
                "Head-pose reference is not human-verified. Use raw angular changes "
                "for exploratory candidate generation, not absolute neutral-direction claims."
            ),
        })
    if row["timestamp_gap_count"] and row["timestamp_gap_count"] > 0:
        issues.append({
            "video_id": row["video_id"], "severity": "WARNING",
            "code": "TIMESTAMP_GAPS",
            "message": f"Found {row['timestamp_gap_count']} timestamp gaps > 1.5x nominal frame step.",
        })

    return row, issues

def main() -> int:
    parser = argparse.ArgumentParser(description="Audit FCAJ per-video feature quality.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--annotation-dir", type=Path, default=DEFAULT_ANNOTATIONS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--only-annotated", action="store_true")
    args = parser.parse_args()

    input_dir = args.input_dir.resolve()
    if not input_dir.is_dir():
        parser.error(f"Feature directory not found: {input_dir}")

    files = sorted(input_dir.rglob("*.csv"))
    files = [p for p in files if "report" not in p.name.lower()]
    if args.only_annotated:
        if not args.annotation_dir.is_dir():
            parser.error(f"Annotation directory not found: {args.annotation_dir}")
        annotated_ids = set()
        for annotation_file in args.annotation_dir.glob("*_verified.csv"):
            try:
                ann = pd.read_csv(annotation_file, usecols=["video_id"])
                annotated_ids.update(Path(str(v)).name for v in ann["video_id"].dropna().unique())
            except Exception:
                continue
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

    if not files:
        parser.error("No feature CSV files selected.")

    rows, issues = [], []
    for i, path in enumerate(files, 1):
        try:
            summary, file_issues = summarize_file(path)
            rows.append(summary)
            issues.extend(file_issues)
            print(
                f"[{i}/{len(files)}] {summary['video_id']}: "
                f"face={summary.get('face_valid_pct', 'NA')}% "
                f"gaze_oob={summary.get('gaze_outside_0_1_count', 'NA')} "
                f"status={summary['status']}"
            )
        except Exception as exc:
            rows.append({
                "video_id": path.stem + ".mp4",
                "feature_csv": str(path),
                "rows": 0,
                "status": "ERROR",
                "error": f"{type(exc).__name__}: {exc}",
            })
            issues.append({
                "video_id": path.stem + ".mp4",
                "severity": "ERROR",
                "code": "CSV_READ_OR_ANALYSIS_FAILURE",
                "message": f"{type(exc).__name__}: {exc}",
            })

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "feature_dir": str(input_dir),
        "files_analyzed": len(files),
        "error_files": sum(r.get("status") == "ERROR" for r in rows),
        "warning_count": sum(i["severity"] == "WARNING" for i in issues),
        "issue_count": len(issues),
        "rows": rows,
        "issues": issues,
        "interpretation": [
            "This is an engineering data-quality audit, not a clinical validation.",
            "Gaze ratios outside [0,1] are flagged, not clipped or deleted.",
            "Unverified head-pose reference must not be interpreted as true neutral gaze direction.",
            "Missing feature values remain missing; no imputation is performed.",
        ],
    }
    (output_dir / "feature_quality_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    pd.DataFrame(rows).to_csv(
        output_dir / "feature_quality_report.csv", index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(issues, columns=["video_id", "severity", "code", "message"]).to_csv(
        output_dir / "feature_quality_issues.csv", index=False, encoding="utf-8-sig"
    )
    print("\n" + "=" * 72)
    print("FCAJ FEATURE QUALITY ANALYSIS COMPLETE")
    print(f"Files analyzed : {len(files)}")
    print(f"Error files    : {report['error_files']}")
    print(f"Warnings       : {report['warning_count']}")
    print(f"Output         : {output_dir}")
    print("=" * 72)
    return 1 if report["error_files"] else 0

if __name__ == "__main__":
    raise SystemExit(main())
