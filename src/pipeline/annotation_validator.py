"""FCAJ Annotation Validator.

Validates human-reviewed interval annotations before frame-level label building.

Run from FCAJ project root:
    python src/pipeline/annotation_validator.py

Optional:
    python src/pipeline/annotation_validator.py --feature-dir data/processed/features/nitymed_full

The validator is read-only with respect to source annotations and feature files.
It writes reports to data/metadata/annotation_validation/.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

SUPPORTED_LABELS = {
    "NORMAL",
    "EYE_CLOSURE",
    "MICROSLEEP",
    "HEAD_NOD",
    "YAWNING",
    "HEAD_TURN",
    "UNCERTAIN",
}
BEHAVIOR_LABELS = {"EYE_CLOSURE", "MICROSLEEP", "HEAD_NOD", "YAWNING", "HEAD_TURN"}
REQUIRED_ANNOTATION_COLUMNS = {
    "video_id",
    "start_sec",
    "end_sec",
    "labels",
    "annotator",
    "annotation_source",
    "review_status",
}
VERIFIED_STATUS = "VERIFIED_BY_ANNOTATOR"
VERIFIED_SOURCE = "HUMAN_VIDEO_REVIEW"

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ANNOTATION_DIR = ROOT / "data" / "labels" / "nitymed" / "verified"
DEFAULT_FEATURE_DIR = ROOT / "data" / "processed" / "features" / "nitymed_full"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "metadata" / "annotation_validation"


def read_csv_rows(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        columns = reader.fieldnames or []
        rows = list(reader)
    return rows, columns


def finite_float(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def split_labels(value: str) -> list[str]:
    return list(dict.fromkeys(
        part.strip().upper()
        for part in str(value or "").split("|")
        if part.strip()
    ))


def index_feature_files(feature_dir: Path | None) -> dict[str, list[Path]]:
    index: dict[str, list[Path]] = defaultdict(list)
    if feature_dir is None or not feature_dir.exists():
        return index

    for path in sorted(feature_dir.rglob("*.csv")):
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file)
                first = next(reader, None)
            if not first:
                continue
            video_id = (first.get("video_id") or "").strip()
            if not video_id:
                continue
            index[Path(video_id).name].append(path)
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    return index


def feature_duration(feature_path: Path) -> tuple[float | None, float | None, str | None]:
    """Return duration estimate, frame period, and any metadata issue."""
    try:
        rows, columns = read_csv_rows(feature_path)
        if not rows:
            return None, None, "Feature CSV is empty."
        if "timestamp_ms" not in columns:
            return None, None, "Feature CSV has no timestamp_ms column."

        times = [finite_float(row.get("timestamp_ms")) for row in rows]
        if any(value is None for value in times):
            return None, None, "Feature CSV contains invalid timestamp_ms."
        numeric_times = [float(value) for value in times]

        if any(b <= a for a, b in zip(numeric_times, numeric_times[1:])):
            return None, None, "Feature timestamps are not strictly increasing."

        deltas = [
            b - a for a, b in zip(numeric_times, numeric_times[1:])
            if b > a
        ]
        frame_period_sec = (sorted(deltas)[len(deltas) // 2] / 1000.0) if deltas else None

        fps = finite_float(rows[0].get("source_fps"))
        source_count = finite_float(rows[0].get("source_frame_count"))

        if fps and fps > 0 and source_count and source_count > 0:
            duration = source_count / fps
        elif frame_period_sec is not None:
            duration = numeric_times[-1] / 1000.0 + frame_period_sec
        else:
            duration = numeric_times[-1] / 1000.0

        return duration, frame_period_sec, None
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return None, None, f"Could not read feature CSV: {exc}"


def validate_annotation_dataset(
    annotation_dir: Path,
    feature_dir: Path | None = None,
) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    video_stats: list[dict[str, Any]] = []
    annotation_files = sorted(annotation_dir.glob("*_verified.csv"))
    feature_index = index_feature_files(feature_dir)

    if not annotation_files:
        errors.append({
            "file": "",
            "row": "",
            "severity": "ERROR",
            "code": "NO_ANNOTATION_FILES",
            "message": f"No *_verified.csv files found in {annotation_dir}",
        })

    all_video_ids: set[str] = set()
    for annotation_path in annotation_files:
        try:
            rows, columns = read_csv_rows(annotation_path)
        except Exception as exc:
            errors.append({
                "file": annotation_path.name,
                "row": "",
                "severity": "ERROR",
                "code": "CSV_READ_ERROR",
                "message": str(exc),
            })
            continue

        missing_columns = sorted(REQUIRED_ANNOTATION_COLUMNS - set(columns))
        if missing_columns:
            errors.append({
                "file": annotation_path.name,
                "row": "",
                "severity": "ERROR",
                "code": "MISSING_COLUMNS",
                "message": f"Missing required columns: {missing_columns}",
            })
            continue

        parsed: list[dict[str, Any]] = []
        file_video_ids: set[str] = set()

        for row_number, row in enumerate(rows, start=2):
            video_id = Path((row.get("video_id") or "").strip()).name
            start = finite_float(row.get("start_sec"))
            end = finite_float(row.get("end_sec"))
            labels = split_labels(row.get("labels", ""))

            def add_error(code: str, message: str) -> None:
                errors.append({
                    "file": annotation_path.name,
                    "row": row_number,
                    "severity": "ERROR",
                    "code": code,
                    "message": message,
                })

            if not video_id:
                add_error("EMPTY_VIDEO_ID", "video_id is empty.")
            else:
                file_video_ids.add(video_id)
                all_video_ids.add(video_id)

            if start is None or end is None:
                add_error("INVALID_TIME", "start_sec/end_sec must be finite numbers.")
            elif start < 0 or end <= start:
                add_error("INVALID_INTERVAL", f"Expected 0 <= start < end; got {start}, {end}.")

            if not labels:
                add_error("EMPTY_LABELS", "labels is empty.")
            unknown = sorted(set(labels) - SUPPORTED_LABELS)
            if unknown:
                add_error("UNKNOWN_LABEL", f"Unsupported labels: {unknown}")
            if "NORMAL" in labels and len(labels) != 1:
                add_error("NORMAL_NOT_STANDALONE", "NORMAL must be used alone.")
            if "UNCERTAIN" in labels and len(labels) != 1:
                add_error("UNCERTAIN_NOT_STANDALONE", "UNCERTAIN must be used alone.")

            status = (row.get("review_status") or "").strip()
            source = (row.get("annotation_source") or "").strip()
            if status != VERIFIED_STATUS:
                add_error(
                    "NOT_VERIFIED",
                    f"Expected review_status={VERIFIED_STATUS}; got {status!r}.",
                )
            if source != VERIFIED_SOURCE:
                add_error(
                    "UNEXPECTED_ANNOTATION_SOURCE",
                    f"Expected annotation_source={VERIFIED_SOURCE}; got {source!r}.",
                )
            if not (row.get("annotator") or "").strip():
                add_error("EMPTY_ANNOTATOR", "annotator is empty.")

            if start is not None and end is not None and end > start and video_id:
                parsed.append({
                    "row": row_number,
                    "video_id": video_id,
                    "start": start,
                    "end": end,
                    "labels": labels,
                    "label_text": "|".join(labels),
                })

        if len(file_video_ids) > 1:
            errors.append({
                "file": annotation_path.name,
                "row": "",
                "severity": "ERROR",
                "code": "MULTIPLE_VIDEO_IDS",
                "message": f"One annotation file contains multiple video IDs: {sorted(file_video_ids)}",
            })

        # Check interval conflicts. Different behavior labels may overlap and
        # will be unioned by the frame-label builder. NORMAL/UNCERTAIN may not.
        parsed.sort(key=lambda item: (item["start"], item["end"], item["row"]))
        for i, left in enumerate(parsed):
            for right in parsed[i + 1:]:
                if right["start"] >= left["end"]:
                    break
                left_set, right_set = set(left["labels"]), set(right["labels"])
                conflict_labels = {"NORMAL", "UNCERTAIN"}
                if left_set & conflict_labels or right_set & conflict_labels:
                    errors.append({
                        "file": annotation_path.name,
                        "row": f"{left['row']},{right['row']}",
                        "severity": "ERROR",
                        "code": "NORMAL_OR_UNCERTAIN_OVERLAP",
                        "message": (
                            f"Intervals overlap but one is NORMAL/UNCERTAIN: "
                            f"rows {left['row']} ({left['label_text']}) and "
                            f"{right['row']} ({right['label_text']})."
                        ),
                    })
                else:
                    shared = sorted(left_set & right_set)
                    if shared:
                        warnings.append({
                            "file": annotation_path.name,
                            "row": f"{left['row']},{right['row']}",
                            "severity": "WARNING",
                            "code": "OVERLAPPING_SAME_BEHAVIOR",
                            "message": (
                                f"Behavior intervals overlap and share labels {shared}; "
                                "check whether these are duplicate event annotations."
                            ),
                        })

        # Exact duplicate intervals are likely accidental duplicate records.
        seen: dict[tuple[float, float, tuple[str, ...]], int] = {}
        for item in parsed:
            key = (item["start"], item["end"], tuple(item["labels"]))
            if key in seen:
                errors.append({
                    "file": annotation_path.name,
                    "row": f"{seen[key]},{item['row']}",
                    "severity": "ERROR",
                    "code": "DUPLICATE_INTERVAL",
                    "message": "Exact duplicate interval and labels.",
                })
            else:
                seen[key] = item["row"]

        video_id = next(iter(file_video_ids), "")
        matched_features = feature_index.get(video_id, []) if video_id else []
        duration = frame_period = None
        feature_path_text = ""

        if feature_dir is not None:
            if len(matched_features) == 0:
                errors.append({
                    "file": annotation_path.name,
                    "row": "",
                    "severity": "ERROR",
                    "code": "FEATURE_FILE_NOT_FOUND",
                    "message": f"No feature CSV found for video_id={video_id!r}.",
                })
            elif len(matched_features) > 1:
                errors.append({
                    "file": annotation_path.name,
                    "row": "",
                    "severity": "ERROR",
                    "code": "AMBIGUOUS_FEATURE_FILE",
                    "message": (
                        f"Multiple feature CSVs found for {video_id}: "
                        f"{[str(path) for path in matched_features]}"
                    ),
                })
            else:
                feature_path_text = str(matched_features[0])
                duration, frame_period, issue = feature_duration(matched_features[0])
                if issue:
                    errors.append({
                        "file": annotation_path.name,
                        "row": "",
                        "severity": "ERROR",
                        "code": "INVALID_FEATURE_TIMELINE",
                        "message": issue,
                    })
                elif duration is not None:
                    tolerance = (frame_period or 0.04) + 0.01
                    for item in parsed:
                        if item["end"] > duration + tolerance:
                            errors.append({
                                "file": annotation_path.name,
                                "row": item["row"],
                                "severity": "ERROR",
                                "code": "INTERVAL_EXCEEDS_VIDEO",
                                "message": (
                                    f"Annotation end {item['end']:.3f}s exceeds "
                                    f"estimated duration {duration:.3f}s."
                                ),
                            })

        # Coverage is based on the union of intervals, not sum (avoids
        # double-counting overlapping multi-label intervals).
        merged: list[list[float]] = []
        for item in parsed:
            if not merged or item["start"] > merged[-1][1]:
                merged.append([item["start"], item["end"]])
            else:
                merged[-1][1] = max(merged[-1][1], item["end"])
        reviewed_seconds = sum(end - start for start, end in merged)

        video_stats.append({
            "video_id": video_id,
            "annotation_file": annotation_path.name,
            "annotation_rows": len(rows),
            "valid_interval_rows": len(parsed),
            "reviewed_union_seconds": round(reviewed_seconds, 3),
            "feature_duration_seconds": round(duration, 3) if duration is not None else "",
            "reviewed_coverage_percent": (
                round(reviewed_seconds / duration * 100, 2)
                if duration and reviewed_seconds <= duration * 1.5
                else ""
            ),
            "feature_csv": feature_path_text,
        })

    report = {
        "annotation_dir": str(annotation_dir),
        "feature_dir": str(feature_dir) if feature_dir else None,
        "annotation_files_found": len(annotation_files),
        "annotated_videos_found": len(all_video_ids),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "videos": video_stats,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate FCAJ verified annotations.")
    parser.add_argument("--annotation-dir", type=Path, default=DEFAULT_ANNOTATION_DIR)
    parser.add_argument("--feature-dir", type=Path, default=DEFAULT_FEATURE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--skip-feature-check",
        action="store_true",
        help="Validate annotation CSVs without matching feature CSVs.",
    )
    args = parser.parse_args()

    annotation_dir = args.annotation_dir.resolve()
    feature_dir = None if args.skip_feature_check else args.feature_dir.resolve()
    if not annotation_dir.is_dir():
        parser.error(f"Annotation directory not found: {annotation_dir}")
    if feature_dir is not None and not feature_dir.is_dir():
        parser.error(f"Feature directory not found: {feature_dir}")

    report = validate_annotation_dataset(annotation_dir, feature_dir)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    json_path = args.output_dir / "annotation_validation_report.json"
    csv_path = args.output_dir / "annotation_validation_issues.csv"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    issue_rows = report["errors"] + report["warnings"]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["file", "row", "severity", "code", "message"],
        )
        writer.writeheader()
        writer.writerows(issue_rows)

    print("=" * 72)
    print("FCAJ ANNOTATION VALIDATION")
    print(f"Annotation files : {report['annotation_files_found']}")
    print(f"Videos           : {report['annotated_videos_found']}")
    print(f"Errors           : {report['error_count']}")
    print(f"Warnings         : {report['warning_count']}")
    print(f"Result           : {'PASS' if report['passed'] else 'FAIL'}")
    print(f"JSON report      : {json_path}")
    print(f"Issues CSV       : {csv_path}")
    for issue in report["errors"][:20]:
        print(f"[ERROR] {issue['file']} row {issue['row']}: {issue['code']} - {issue['message']}")
    for issue in report["warnings"][:10]:
        print(f"[WARN]  {issue['file']} row {issue['row']}: {issue['code']} - {issue['message']}")
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
