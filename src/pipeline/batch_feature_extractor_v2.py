"""FCAJ NITYMED: offline EAR/MAR/iris and transparent head-pose references.

Put beside gaze_behavior_extractor.py, then run from project root:
    python src/pipeline/batch_feature_extractor_v2.py --max-frames 150
    python src/pipeline/batch_feature_extractor_v2.py

Optional manually reviewed reference windows, JSON object mapping video filenames to
[start_sec, end_sec], e.g. {"P1042787_720.mp4": [28.0, 30.0]}.
Only supply an interval AFTER watching it and confirming a straight-ahead head pose.
    python src/pipeline/batch_feature_extractor_v2.py --reference-json data/labels/nitymed/neutral_reference.json

Raw Euler values are MediaPipe camera-coordinate estimates, NOT calibrated driver
look-forward angles. Relative angles use either a reviewed user reference interval
or an explicitly unverified automatically estimated frequent posture; the latter
must not be interpreted as neutral. Video frames and biometric imagery are not saved.
"""
import argparse
import sys
import csv
import json
import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.pipeline.gaze_behavior_extractor import (
    LEFT_EYE, RIGHT_EYE, eye_aspect_ratio, mouth_aspect_ratio,
    estimate_gaze, get_rotation, project_rotation, relative_pose,
)

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / 'models' / 'mediapipe' / 'face_landmarker.task'
INPUT = ROOT / 'data' / 'raw' / 'nitymed'
OUTPUT = ROOT / 'data' / 'features' / 'nitymed_v2'

FIELDS = [
    'video_id', 'frame_index', 'timestamp_ms', 'face_valid',
    'ear_left', 'ear_right', 'ear', 'mar',
    'rotation_valid', 'gaze_valid', 'gaze_x_raw', 'gaze_y_raw',
    'pitch_raw_deg', 'yaw_raw_deg', 'roll_raw_deg',
    'reference_type', 'reference_verified', 'reference_quality',
    'pose_valid', 'pitch_deg', 'yaw_deg', 'roll_deg',
    'gaze_x_delta', 'gaze_y_delta',
]


def rounded(x):
    return round(float(x), 6)


def angle_from(reference, rotation):
    # angular distance in degrees between two SO(3) rotations
    cos_theta = np.clip((np.trace(rotation @ reference.T) - 1.0) / 2.0, -1.0, 1.0)
    return float(np.degrees(np.arccos(cos_theta)))


def estimate_unverified_reference(rotations):
    """Find a robust common orientation; NEVER call it calibrated neutral."""
    if len(rotations) < 10:
        return None, 'insufficient_pose_frames'
    collection = list(rotations.values())
    reference = project_rotation(np.sum(collection, axis=0))
    for _ in range(4):
        distances = np.array([angle_from(reference, r) for r in collection])
        cutoff = min(25.0, max(8.0, float(np.percentile(distances, 60))))
        inliers = [r for r, dist in zip(collection, distances) if dist <= cutoff]
        if len(inliers) < 10:
            break
        reference = project_rotation(np.sum(inliers, axis=0))
    median_deviation = np.median([angle_from(reference, r) for r in collection])
    quality = 'consistent' if median_deviation < 12 else 'variable_posture'
    # 'consistent' only describes concentration, NOT looking straight.
    return reference, quality


def resolve_reference(rotations, times, gaze_by_frame, interval):
    if interval is not None:
        start, end = interval
        selected = [i for i, t in times.items()
                    if start <= t < end and i in rotations]
        if len(selected) < 10:
            return None, None, 'manual_interval_insufficient', False, 'insufficient_frames'
        # Reference is verified only as a USER-REVIEWED interval, not calibrated by sensor.
        r = project_rotation(np.sum([rotations[i] for i in selected], axis=0))
        g = np.median([gaze_by_frame[i] for i in selected if i in gaze_by_frame], axis=0) \
            if any(i in gaze_by_frame for i in selected) else None
        return r, g, 'user_reviewed_interval', True, 'user_reviewed'

    r, quality = estimate_unverified_reference(rotations)
    if r is None:
        return None, None, 'unavailable', False, quality
    # Gaze baseline is only a video-relative reference; not visual fixation.
    g = np.median(np.array(list(gaze_by_frame.values())), axis=0) if gaze_by_frame else None
    return r, g, 'auto_frequent_pose_unverified', False, quality


def extract(video, output, detector, max_frames, interval):
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f'Cannot open {video}')
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    if not np.isfinite(fps) or fps <= 0:
        cap.release()
        raise RuntimeError(f'Invalid video FPS: {fps}')
    source_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    rows, rotations, gazes, times = [], {}, {}, {}
    prev_ts = -1
    started = time.perf_counter()
    try:
        while max_frames <= 0 or len(rows) < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            idx = len(rows)  # zero-based internal index
            h, w = frame.shape[:2]
            nominal_ms = round(idx * 1000.0 / fps)
            source_ms = float(cap.get(cv2.CAP_PROP_POS_MSEC))
            ts = round(source_ms) if np.isfinite(source_ms) and source_ms >= 0 else nominal_ms
            if ts <= prev_ts:
                ts = max(prev_ts + 1, nominal_ms)
            prev_ts = ts
            times[idx] = ts / 1000.0

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            detection = detector.detect_for_video(image, ts)
            row = {k: '' for k in FIELDS}
            row.update(video_id=video.name, frame_index=idx + 1, timestamp_ms=ts,
                       face_valid=0, rotation_valid=0, gaze_valid=0, pose_valid=0,
                       reference_verified=0)
            if detection.face_landmarks:
                row['face_valid'] = 1
                landmarks = detection.face_landmarks[0]
                a = eye_aspect_ratio(landmarks, LEFT_EYE, w, h)
                b = eye_aspect_ratio(landmarks, RIGHT_EYE, w, h)
                ear = (a + b) / 2 if a is not None and b is not None else None
                mar = mouth_aspect_ratio(landmarks, w, h)
                for name, val in [('ear_left', a), ('ear_right', b), ('ear', ear), ('mar', mar)]:
                    if val is not None and np.isfinite(val):
                        row[name] = rounded(val)
                rot = get_rotation(detection)
                if rot is not None:
                    rotations[idx] = rot
                    row['rotation_valid'] = 1
                    # RQDecomp3x3 convention as in original project; these are uncalibrated.
                    p, y, roll = cv2.RQDecomp3x3(rot)[0]
                    row.update(pitch_raw_deg=rounded(p), yaw_raw_deg=rounded(y),
                               roll_raw_deg=rounded(roll))
                gaze = estimate_gaze(landmarks, w, h, ear)
                if gaze is not None:
                    gazes[idx] = gaze
                    row.update(gaze_valid=1, gaze_x_raw=rounded(gaze[0]),
                               gaze_y_raw=rounded(gaze[1]))
            rows.append(row)
            if len(rows) % 500 == 0:
                print(f'  {video.name}: {len(rows)} frames', flush=True)
    finally:
        cap.release()

    ref_rot, ref_gaze, ref_type, verified, ref_quality = resolve_reference(
        rotations, times, gazes, interval)
    for idx, row in enumerate(rows):
        row['reference_type'] = ref_type
        row['reference_verified'] = int(verified)
        row['reference_quality'] = ref_quality
        if ref_rot is not None and idx in rotations:
            p, y, roll = relative_pose(rotations[idx], ref_rot)
            row.update(pose_valid=1, pitch_deg=rounded(p), yaw_deg=rounded(y),
                       roll_deg=rounded(roll))
        if ref_gaze is not None and idx in gazes:
            delta = gazes[idx] - ref_gaze
            row.update(gaze_x_delta=rounded(delta[0]), gaze_y_delta=rounded(delta[1]))
    with output.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return {
        'video_id': video.name, 'source_fps': fps, 'source_frame_count': source_count,
        'processed_frames': len(rows),
        'face_valid_frames': sum(int(r['face_valid']) for r in rows),
        'rotation_valid_frames': len(rotations), 'relative_pose_frames':
            sum(int(r['pose_valid']) for r in rows),
        'gaze_valid_frames': len(gazes),
        'reference_type': ref_type, 'reference_verified': verified,
        'reference_quality': ref_quality,
        'review_interval_sec': interval,
        'elapsed_processing_sec': round(time.perf_counter() - started, 2),
        'output_csv': str(output),
        'warning': 'Auto baseline is NOT a neutral head pose. Raw camera angles are also uncalibrated.',
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input-dir', type=Path, default=INPUT)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--max-frames', type=int, default=0)
    parser.add_argument('--reference-json', type=Path,
                        help='Optional JSON mapping reviewed neutral intervals to video files')
    args = parser.parse_args()
    if not MODEL.is_file():
        parser.error(f'Missing MediaPipe model: {MODEL}')
    intervals = {}
    if args.reference_json:
        intervals = json.loads(args.reference_json.read_text(encoding='utf-8'))
        if not isinstance(intervals, dict):
            parser.error('Reference JSON must be a filename-to-[start,end] mapping')
        for name, pair in intervals.items():
            if (not isinstance(pair, list) or len(pair) != 2 or
                    not all(isinstance(v, (int, float)) for v in pair) or pair[1] <= pair[0]):
                parser.error(f'Invalid reference interval for {name}: {pair}')
    videos = sorted(args.input_dir.glob('*.mp4'))
    if not videos:
        parser.error(f'No MP4 files in: {args.input_dir}')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    opts = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1, output_facial_transformation_matrixes=True,
    )
    report = []
    for video in videos:
        print(f'Processing: {video.name}', flush=True)
        try:
            # Separate detector avoids carrying tracking state between distinct videos.
            with mp.tasks.vision.FaceLandmarker.create_from_options(opts) as detector:
                result = extract(video, args.output_dir / (video.stem + '.csv'),
                                 detector, args.max_frames, intervals.get(video.name))
            report.append(result)
            print(f"  DONE: {result['processed_frames']} frames; ref={result['reference_type']}")
        except Exception as exc:
            report.append({'video_id': video.name, 'error': f'{type(exc).__name__}: {exc}'})
            print(f'  FAILED: {exc}')
    (args.output_dir / 'extraction_report.json').write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    if any('error' in item for item in report):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
