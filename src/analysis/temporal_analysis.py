"""Temporal feature quality analysis for FCAJ driver monitoring.

Usage (from project root):
    python src/analysis/temporal_analysis.py
    python src/analysis/temporal_analysis.py --input data/features/features_....csv

Only creates exploratory event *candidates*. It does NOT label drowsiness/yawning.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # Save figures without opening GUI windows.
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

REQUIRED = [
    "frame_index", "timestamp_ms", "face_valid", "pose_valid", "calibrated",
    "ear_left", "ear_right", "ear", "mar", "pitch_deg", "yaw_deg", "roll_deg",
]
FEATURES = ["ear", "mar", "pitch_deg", "yaw_deg", "roll_deg"]


def find_latest_csv() -> Path:
    files = sorted((PROJECT_ROOT / "data/features").glob("features_*.csv"), key=lambda p: p.stat().st_mtime)
    if not files:
        raise FileNotFoundError("No files found under data/features/features_*.csv. Pass --input PATH.")
    return files[-1]


def robust_outliers(values: pd.Series, valid: pd.Series, z_threshold: float = 6.0) -> pd.Series:
    """Mark possible outliers for review, without removing or overwriting them."""
    result = pd.Series(False, index=values.index)
    x = values[valid & values.notna()]
    if len(x) < 10:
        return result
    median = x.median()
    mad = (x - median).abs().median()
    if not np.isfinite(mad) or mad < 1e-12:
        return result
    robust_z = 0.67448975 * (values - median).abs() / mad
    return (robust_z > z_threshold).fillna(False)


def find_events(df: pd.DataFrame, metric: str, threshold: float,
                direction: str, min_duration_s: float, gap_ms: float) -> list[dict]:
    """Find threshold-crossing runs; split on timestamp gaps or invalid measurements."""
    if direction == "below":
        active = df[metric].lt(threshold)
    else:
        active = df[metric].gt(threshold)
    active = active & df["face_valid"].eq(1) & df[metric].notna()

    events = []
    start = None
    prev = None

    def flush(a: int | None, b: int | None) -> None:
        if a is None or b is None:
            return
        duration = float((df.at[b, "timestamp_ms"] - df.at[a, "timestamp_ms"]) / 1000)
        if duration >= min_duration_s:
            events.append({
                "feature": metric,
                "rule": f"{direction} {threshold}",
                "start_frame": int(df.at[a, "frame_index"]),
                "end_frame": int(df.at[b, "frame_index"]),
                "start_s": round(float(df.at[a, "time_s"]), 3),
                "end_s": round(float(df.at[b, "time_s"]), 3),
                "duration_s": round(duration, 3),
                "sample_count": int(b - a + 1),
                "peak_value": round(float(df.loc[a:b, metric].min() if direction == "below" else df.loc[a:b, metric].max()), 5),
            })

    for i in range(len(df)):
        contiguous = prev is not None and 0 < (df.at[i, "timestamp_ms"] - df.at[prev, "timestamp_ms"]) <= gap_ms
        if bool(active.iat[i]):
            if start is None:
                start = i
            elif not contiguous:
                flush(start, prev)
                start = i
        else:
            flush(start, prev)
            start = None
        prev = i
    if start is not None:
        flush(start, prev)
    return events


def plot_features(df: pd.DataFrame, events: list[dict], target: Path) -> None:
    color = {"ear": "#16804A", "mar": "#B8860B", "pitch_deg": "#2975A8",
             "yaw_deg": "#AA4F85", "roll_deg": "#8263AC"}
    for name in FEATURES:
        fig, ax = plt.subplots(figsize=(12, 3.4))
        ax.plot(df["time_s"], df[name], color=color[name], linewidth=1.15)
        for event in events:
            if event["feature"] == name:
                ax.axvspan(event["start_s"], event["end_s"], color=color[name], alpha=0.16)
        gap_times = df.loc[df["timestamp_gap"], "time_s"]
        for x in gap_times:
            ax.axvline(x, linestyle="--", color="red", alpha=0.6, linewidth=0.9)
        ax.set(title=f"{name.upper()} over time", xlabel="Time (seconds)", ylabel=name)
        ax.grid(alpha=0.25)
        fig.tight_layout()
        fig.savefig(target / f"{name}.png", dpi=150)
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze temporal driver-monitoring features from CSV")
    parser.add_argument("--input", type=Path, help="CSV file (default: most recent data/features/features_*.csv)")
    parser.add_argument("--output-dir", type=Path, help="Output folder (default: experiments/temporal_analysis/<input_stem>)")
    parser.add_argument("--gap-ms", type=float, default=100.0, help="Split events at gaps longer than this (default 100 ms)")
    parser.add_argument("--ear-threshold", type=float, default=0.08, help="Exploratory low-EAR threshold")
    parser.add_argument("--mar-threshold", type=float, default=0.30, help="Exploratory high-MAR threshold")
    parser.add_argument("--min-event-s", type=float, default=0.0, help="Minimum event duration in seconds")
    args = parser.parse_args()
    if args.gap_ms <= 0 or args.min_event_s < 0:
        parser.error("--gap-ms must be > 0, and --min-event-s must be >= 0")

    source = args.input or find_latest_csv()
    if not source.is_file():
        parser.error(f"CSV does not exist: {source}")
    output = args.output_dir or PROJECT_ROOT / "experiments/temporal_analysis" / source.stem
    output.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(source)
    missing = sorted(set(REQUIRED) - set(df.columns))
    if missing:
        parser.error(f"Missing required CSV columns: {', '.join(missing)}")
    if df.empty:
        parser.error("Input CSV is empty")
    for col in REQUIRED:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if df[["frame_index", "timestamp_ms"]].isna().any().any():
        parser.error("frame_index or timestamp_ms contains invalid/non-numeric values")
    if df["timestamp_ms"].diff().dropna().le(0).any():
        parser.error("Timestamps are not strictly increasing; fix source before temporal analysis")

    df["time_s"] = (df["timestamp_ms"] - df["timestamp_ms"].iloc[0]) / 1000
    df["dt_ms"] = df["timestamp_ms"].diff()
    df["timestamp_gap"] = df["dt_ms"] > args.gap_ms
    df["ear_suspected_outlier"] = robust_outliers(df["ear"], df["face_valid"].eq(1))
    df["mar_suspected_outlier"] = robust_outliers(df["mar"], df["face_valid"].eq(1))
    valid_pose = df["pose_valid"].eq(1) & df["calibrated"].eq(1)
    for col in ["pitch_deg", "yaw_deg", "roll_deg"]:
        df[col + "_suspected_outlier"] = robust_outliers(df[col], valid_pose)

    events = find_events(df, "ear", args.ear_threshold, "below", args.min_event_s, args.gap_ms)
    events += find_events(df, "mar", args.mar_threshold, "above", args.min_event_s, args.gap_ms)
    events.sort(key=lambda e: e["start_s"])

    duration = (df["timestamp_ms"].iloc[-1] - df["timestamp_ms"].iloc[0]) / 1000
    stats = {}
    for feature in FEATURES:
        s = df[feature].dropna()
        stats[feature] = ({"count": int(s.size), "min": float(s.min()), "median": float(s.median()), "max": float(s.max())}
                          if not s.empty else {"count": 0, "min": None, "median": None, "max": None})

    report = {
        "source_file": str(source),
        "frames": int(len(df)),
        "duration_seconds": round(float(duration), 3),
        "estimated_fps": round(float((len(df) - 1) / duration), 3) if duration > 0 else None,
        "valid_face_frames": int(df["face_valid"].eq(1).sum()),
        "valid_pose_frames": int(valid_pose.sum()),
        "pose_missing_or_uncalibrated_frames": int((~valid_pose).sum()),
        "timestamp_gap_count": int(df["timestamp_gap"].sum()),
        "maximum_gap_ms": float(df["dt_ms"].max()) if len(df) > 1 else None,
        "missing_values": {c: int(df[c].isna().sum()) for c in FEATURES},
        "suspected_outliers": {c: int(df[c + "_suspected_outlier"].sum()) for c in FEATURES},
        "statistics": stats,
        "exploratory_thresholds": {"ear_below": args.ear_threshold, "mar_above": args.mar_threshold, "gap_ms": args.gap_ms},
        "candidate_events": events,
        "warning": "Candidate events are NOT verified drowsiness/yawn labels; outliers are flagged, not removed. Missing values are not filled.",
    }

    df.to_csv(output / "features_annotated.csv", index=False, na_rep="")
    pd.DataFrame(events, columns=["feature", "rule", "start_frame", "end_frame", "start_s", "end_s", "duration_s", "sample_count", "peak_value"]).to_csv(output / "candidate_events.csv", index=False)
    (output / "quality_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    plot_features(df, events, output)

    print(f"Input: {source}")
    print(f"Frames: {len(df)} | Duration: {duration:.2f}s | Estimated FPS: {report['estimated_fps']}")
    print(f"Face valid: {report['valid_face_frames']} | Pose valid: {report['valid_pose_frames']}")
    print(f"Gaps > {args.gap_ms:g}ms: {report['timestamp_gap_count']} | Largest gap: {report['maximum_gap_ms']}ms")
    print(f"Candidate low-EAR runs: {sum(e['feature'] == 'ear' for e in events)}")
    print(f"Candidate high-MAR runs: {sum(e['feature'] == 'mar' for e in events)}")
    print("WARNING: threshold events are NOT ground-truth behavior labels.")
    print(f"Outputs saved in: {output.resolve()}")


if __name__ == "__main__":
    main()
