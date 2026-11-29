"""FCAJ NITYMED: feature CSV quality checks + heuristic review candidates.

Offline analysis only. Candidate segments are NOT verified labels or diagnoses.
Usage:
  python src/analysis/nitymed_candidate_analyzer.py
  python src/analysis/nitymed_candidate_analyzer.py --input-dir data/features/nitymed
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / 'data' / 'features' / 'nitymed'
DEFAULT_OUTPUT = ROOT / 'data' / 'labels' / 'nitymed' / 'candidates'
REQUIRED = {'frame_index', 'timestamp_ms', 'face_valid', 'ear', 'mar', 'gaze_valid', 'pose_valid'}


def detect_segments(times_s: np.ndarray, mask: np.ndarray, *, min_duration: float,
                    gap_tolerance: float, max_step: float):
    """Merge short gaps, but never bridge large missing timestamps."""
    idx = np.flatnonzero(mask)
    if not len(idx):
        return []
    groups = []
    start = last = int(idx[0])
    for raw in idx[1:]:
        i = int(raw)
        # Adjacent positives separated by a large timestamp gap MUST be split.
        actual_delta = float(times_s[i] - times_s[last])
        if actual_delta <= gap_tolerance + max_step and actual_delta > 0:
            last = i
        else:
            groups.append((start, last))
            start = last = i
    groups.append((start, last))
    output = []
    for first, last in groups:
        duration = float(times_s[last] - times_s[first] + max_step)
        if duration >= min_duration:
            output.append((first, last, duration))
    return output


def analyze(csv_path: Path, out_dir: Path):
    data = pd.read_csv(csv_path)
    missing_cols = REQUIRED - set(data.columns)
    if missing_cols:
        raise ValueError(f'Missing columns {sorted(missing_cols)}')
    if data.empty:
        raise ValueError('No feature rows')
    for field in ['frame_index','timestamp_ms','face_valid','ear','mar','gaze_valid','pose_valid']:
        data[field] = pd.to_numeric(data[field], errors='coerce')
    # Do not quietly sort corrupted timestamps; their order should match frame order.
    t = data.timestamp_ms.to_numpy(dtype=float) / 1000
    dt = np.diff(t)
    positive = dt[np.isfinite(dt) & (dt > 0)]
    nominal_step = float(np.median(positive)) if len(positive) else 0.04
    max_step = max(0.001, nominal_step)
    valid_time = bool(np.isfinite(t).all() and len(dt) > 0 and (dt > 0).all())
    if not valid_time:
        raise ValueError('Invalid timestamps: missing or non-increasing')
    ear = data.ear.to_numpy(dtype=float)
    mar = data.mar.to_numpy(dtype=float)
    valid_face = data.face_valid.eq(1).to_numpy()
    valid_ear = valid_face & np.isfinite(ear) & (ear >= 0) & (ear <= 1.5)
    valid_mar = valid_face & np.isfinite(mar) & (mar >= 0) & (mar <= 3)

    # Deliberately conservative PROVISIONAL thresholds. Not clinical/validated.
    ear_med = float(np.median(ear[valid_ear])) if valid_ear.any() else float('nan')
    mar_med = float(np.median(mar[valid_mar])) if valid_mar.any() else float('nan')
    low_ear_threshold = min(0.16, 0.70 * ear_med) if np.isfinite(ear_med) else None
    high_mar_threshold = max(0.25, mar_med + 0.15) if np.isfinite(mar_med) else None

    candidates = []
    schemes = [
        ('LOW_EAR_REVIEW', valid_ear & (ear < low_ear_threshold) if low_ear_threshold is not None else np.zeros(len(t),dtype=bool), .25, low_ear_threshold, 'ear'),
        ('HIGH_MAR_REVIEW', valid_mar & (mar > high_mar_threshold) if high_mar_threshold is not None else np.zeros(len(t),dtype=bool), .40, high_mar_threshold, 'mar'),
    ]
    for kind, mask, minimum, threshold, feature in schemes:
        for first, last, duration in detect_segments(t, mask, min_duration=minimum,
                                                     gap_tolerance=0.12, max_step=max_step):
            values = (ear if feature == 'ear' else mar)[first:last+1]
            candidate_value = float(np.nanmin(values)) if feature == 'ear' else float(np.nanmax(values))
            candidates.append({
                'video_id': csv_path.stem + '.mp4',
                'candidate_type': kind,
                'start_sec': round(float(t[first]), 3),
                'end_sec': round(float(t[last] + max_step), 3),
                'duration_sec': round(duration, 3),
                'start_frame': int(data.frame_index.iloc[first]),
                'end_frame': int(data.frame_index.iloc[last]),
                'threshold_used': round(float(threshold), 5),
                'peak_feature_value': round(candidate_value, 5),
                'review_label': 'UNREVIEWED',
                'note': 'Heuristic suggestion only; inspect source video.'
            })

    quality = {
        'video_id':csv_path.stem+'.mp4',
        'rows':int(len(data)),
        'first_time_sec':round(float(t[0]),3),
        'last_time_sec':round(float(t[-1]),3),
        'nominal_frame_step_ms':round(max_step*1000,3),
        'timestamp_large_gap_count':int(np.sum(dt > 1.5*max_step)),
        'frame_index_gap_count':int(np.sum(np.diff(data.frame_index.to_numpy(dtype=float)) != 1)),
        'face_valid_pct':round(100*float(np.mean(valid_face)),2),
        'ear_valid_pct':round(100*float(np.mean(valid_ear)),2),
        'mar_valid_pct':round(100*float(np.mean(valid_mar)),2),
        'gaze_valid_pct':round(100*float(np.mean(data.gaze_valid.eq(1))),2),
        'pose_valid_pct':round(100*float(np.mean(data.pose_valid.eq(1))),2),
        'ear_median':round(ear_med,5) if np.isfinite(ear_med) else None,
        'mar_median':round(mar_med,5) if np.isfinite(mar_med) else None,
        'low_ear_threshold':round(low_ear_threshold,5) if low_ear_threshold is not None else None,
        'high_mar_threshold':round(high_mar_threshold,5) if high_mar_threshold is not None else None,
        'low_ear_candidates':sum(c['candidate_type']=='LOW_EAR_REVIEW' for c in candidates),
        'high_mar_candidates':sum(c['candidate_type']=='HIGH_MAR_REVIEW' for c in candidates),
        'warning':'Candidate events are not YAWNING/MICROSLEEP ground-truth labels. Unflagged intervals must also be reviewed.'
    }

    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(13, 6))
    for ax, values, label, th, kind in [
        (axes[0], ear, 'EAR (eye openness proxy)', low_ear_threshold, 'LOW_EAR_REVIEW'),
        (axes[1], mar, 'MAR (mouth openness proxy)', high_mar_threshold, 'HIGH_MAR_REVIEW')
    ]:
        ax.plot(t, values, linewidth=1)
        if th is not None:
            ax.axhline(th, linestyle='--', linewidth=1, label=f'Provisional threshold {th:.3f}')
        for c in candidates:
            if c['candidate_type'] == kind:
                ax.axvspan(c['start_sec'],c['end_sec'], alpha=0.2)
        ax.set_ylabel(label)
        ax.grid(alpha=0.2)
        ax.legend(loc='upper right', fontsize=8)
    axes[-1].set_xlabel('Video time (seconds)')
    fig.suptitle(csv_path.stem + ' — exploratory candidate review (NOT labels)')
    fig.tight_layout()
    fig.savefig(out_dir / (csv_path.stem + '_features.png'), dpi=150)
    plt.close(fig)
    return quality,candidates


def main():
    parser=argparse.ArgumentParser(description='NITYMED feature quality and candidate time segments')
    parser.add_argument('--input-dir',type=Path,default=DEFAULT_INPUT)
    parser.add_argument('--output-dir',type=Path,default=DEFAULT_OUTPUT)
    args=parser.parse_args()
    csvs=sorted(p for p in args.input_dir.glob('*.csv') if p.name != 'extraction_report.csv')
    if not csvs:
        parser.error(f'No CSV in {args.input_dir}')
    args.output_dir.mkdir(parents=True,exist_ok=True)
    qualities=[]; all_candidates=[]
    for path in csvs:
        try:
            quality,candidates=analyze(path,args.output_dir)
            qualities.append(quality); all_candidates.extend(candidates)
            print(f"{path.stem}: rows={quality['rows']}, face={quality['face_valid_pct']}%, "
                  f"EAR-review={quality['low_ear_candidates']}, MAR-review={quality['high_mar_candidates']}")
        except Exception as exc:
            print(f'FAILED {path.name}: {exc}')
            qualities.append({'video_id':path.stem+'.mp4','error':str(exc)})
    pd.DataFrame(all_candidates,columns=[
        'video_id','candidate_type','start_sec','end_sec','duration_sec','start_frame',
        'end_frame','threshold_used','peak_feature_value','review_label','note'
    ]).sort_values(['video_id','start_sec']).to_csv(args.output_dir/'candidate_segments.csv',index=False,encoding='utf-8-sig')
    with (args.output_dir/'quality_report.json').open('w',encoding='utf-8') as f:
        json.dump(qualities,f,indent=2,ensure_ascii=False)
    print(f'\nTotal candidate segments: {len(all_candidates)}')
    print('Saved to:',args.output_dir)
    if any('error' in q for q in qualities):
        raise SystemExit(1)

if __name__=='__main__':
    main()
