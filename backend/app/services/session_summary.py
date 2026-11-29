"""Read a bounded snapshot of the current process's most recent live CSV."""

import csv
import math
from collections import Counter
from itertools import islice
from pathlib import Path


FEATURES = ("ear_left", "ear_right", "ear", "mar", "pitch_deg", "yaw_deg", "roll_deg")


def summarize_session(status: dict) -> dict:
    path = status["output_file"]
    counts = Counter()
    sums = Counter()
    samples = Counter()
    frames = face_frames = pose_frames = 0
    duration_ms = 0.0
    if path and status["frames_logged"]:
        with Path(path).open(encoding="utf-8-sig", newline="") as source:
            for row in islice(csv.DictReader(source), status["frames_logged"]):
                frames += 1
                face_frames += row.get("face_valid") == "1"
                pose_frames += row.get("pose_valid") == "1"
                if row.get("driver_state"):
                    counts[row["driver_state"]] += 1
                duration_ms = float(row["timestamp_ms"])
                for key in FEATURES:
                    value = row.get(key)
                    if value and math.isfinite(number := float(value)):
                        sums[key] += number
                        samples[key] += 1
    return {
        "session_id": status["session_id"],
        "active": status["active"],
        "frames_logged": frames,
        "face_frames": face_frames,
        "pose_frames": pose_frames,
        "duration_ms": duration_ms,
        "driver_state_counts": dict(counts),
        "features": {
            key: {"samples": samples[key], "mean": round(sums[key] / samples[key], 6) if samples[key] else None}
            for key in FEATURES
        },
    }
