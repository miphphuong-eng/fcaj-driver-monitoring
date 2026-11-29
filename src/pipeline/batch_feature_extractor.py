"""FCAJ NITYMED offline batch feature extraction.

Place next to gaze_behavior_extractor.py in src/pipeline/.
Run from project root:
    python src/pipeline/batch_feature_extractor.py --max-frames 150
    python src/pipeline/batch_feature_extractor.py

Reuses the exact EAR/MAR/iris-gaze/rotation functions from the existing
webcam extractor; no need to modify the existing webcam scripts.

Important: 'auto-reference' is NOT neutral head/gaze calibration. It is only
an empirical baseline from the first 25 suitable frames of each video.
Video labels are intentionally not inferred here.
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
    LEFT_EYE, RIGHT_EYE, GAZE_MIN_EAR,
    eye_aspect_ratio, mouth_aspect_ratio, estimate_gaze,
    get_rotation, project_rotation, relative_pose,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / 'data' / 'raw' / 'nitymed'
DEFAULT_OUTPUT = ROOT / 'data' / 'features' / 'nitymed'
MODEL_PATH = ROOT / 'models' / 'mediapipe' / 'face_landmarker.task'
REFERENCE_FRAMES = 25

COLUMNS = [
    'video_id', 'frame_index', 'timestamp_ms', 'face_valid',
    'ear_left', 'ear_right', 'ear', 'mar',
    'rotation_valid', 'pose_valid', 'calibrated', 'reference_type',
    'pitch_deg', 'yaw_deg', 'roll_deg',
    'gaze_valid', 'gaze_x_raw', 'gaze_y_raw',
    'gaze_x_delta', 'gaze_y_delta',
]


def r6(value):
    return round(float(value), 6)


def extract_one(video_path, output_path, detector, max_frames=0):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f'OpenCV cannot open {video_path}')
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    if not np.isfinite(fps) or fps <= 0:
        cap.release()
        raise RuntimeError(f'Invalid source FPS for {video_path}: {fps}')

    expected_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frames = faces = valid_gaze = valid_rotation = pose_frames = 0
    previous_ts = -1
    ref_rotations, ref_gazes = [], []
    reference_rotation = reference_gaze = None
    started = time.perf_counter()

    try:
        with output_path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS)
            writer.writeheader()
            while max_frames <= 0 or frames < max_frames:
                ok, frame = cap.read()
                if not ok:
                    break
                frames += 1
                h, w = frame.shape[:2]
                # Original presentation timestamps if available, frame-rate fallback
                # when OpenCV returns missing/nonmonotonic CAP_PROP_POS_MSEC.
                source_ts = float(cap.get(cv2.CAP_PROP_POS_MSEC))
                nominal_ts = round((frames - 1) * 1000.0 / fps)
                if np.isfinite(source_ts) and source_ts >= 0:
                    proposed_ts = round(source_ts)
                else:
                    proposed_ts = nominal_ts
                if proposed_ts <= previous_ts:
                    proposed_ts = max(previous_ts + 1, nominal_ts)
                previous_ts = proposed_ts

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                result = detector.detect_for_video(image, proposed_ts)
                row = {key: '' for key in COLUMNS}
                row.update(video_id=video_path.name, frame_index=frames,
                           timestamp_ms=proposed_ts, face_valid=0, rotation_valid=0,
                           pose_valid=0, gaze_valid=0, calibrated=0,
                           reference_type='auto_first_valid_frames_unverified')

                if result.face_landmarks:
                    faces += 1
                    row['face_valid'] = 1
                    points = result.face_landmarks[0]
                    a = eye_aspect_ratio(points, LEFT_EYE, w, h)
                    b = eye_aspect_ratio(points, RIGHT_EYE, w, h)
                    ear = (a + b) / 2 if a is not None and b is not None else None
                    mar = mouth_aspect_ratio(points, w, h)
                    for name, value in [('ear_left', a), ('ear_right', b),
                                        ('ear', ear), ('mar', mar)]:
                        if value is not None and np.isfinite(value):
                            row[name] = r6(value)

                    rotation = get_rotation(result)
                    if rotation is not None:
                        valid_rotation += 1
                        row['rotation_valid'] = 1
                    gaze = estimate_gaze(points, w, h, ear)
                    if gaze is not None:
                        valid_gaze += 1
                        row['gaze_valid'] = 1
                        row['gaze_x_raw'] = r6(gaze[0])
                        row['gaze_y_raw'] = r6(gaze[1])

                    # Automatically build an UNVERIFIED reference, not a true
                    # camera-facing calibration. First 25 valid face/eye frames.
                    if reference_rotation is None and rotation is not None and gaze is not None and ear is not None and ear >= GAZE_MIN_EAR:
                        ref_rotations.append(rotation)
                        ref_gazes.append(gaze)
                        if len(ref_rotations) >= REFERENCE_FRAMES:
                            reference_rotation = project_rotation(np.sum(ref_rotations, axis=0))
                            reference_gaze = np.median(np.array(ref_gazes), axis=0)
                    if reference_rotation is not None:
                        row['calibrated'] = 0  # intentionally no verified neutral calibration
                        if rotation is not None:
                            pitch, yaw, roll = relative_pose(rotation, reference_rotation)
                            row.update(pose_valid=1, pitch_deg=r6(pitch),
                                       yaw_deg=r6(yaw), roll_deg=r6(roll))
                            pose_frames += 1
                        if gaze is not None:
                            delta = gaze - reference_gaze
                            row['gaze_x_delta'] = r6(delta[0])
                            row['gaze_y_delta'] = r6(delta[1])

                writer.writerow(row)
                if frames % 250 == 0:
                    stream.flush()
                    print(f'  {video_path.name}: {frames} frames', flush=True)
    finally:
        cap.release()

    duration = time.perf_counter() - started
    return {
        'video_id': video_path.name,
        'source_fps': round(fps, 3),
        'source_frame_count': expected_frames,
        'processed_frames': frames,
        'face_valid_frames': faces,
        'face_valid_pct': round(100 * faces / frames, 2) if frames else 0,
        'gaze_valid_frames': valid_gaze,
        'rotation_valid_frames': valid_rotation,
        'relative_pose_frames': pose_frames,
        'auto_reference_available': reference_rotation is not None,
        'neutral_calibration_verified': False,
        'elapsed_processing_sec': round(duration, 2),
        'output_csv': str(output_path),
        'notes': 'No behavioral labels. Pose/gaze deltas use unverified first-frame reference.',
    }


def main():
    parser = argparse.ArgumentParser(description='Extract NITYMED temporal features from MP4')
    parser.add_argument('--input-dir', type=Path, default=DEFAULT_INPUT)
    parser.add_argument('--output-dir', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--max-frames', type=int, default=0,
                        help='Per video test limit; 0 means process all frames')
    args = parser.parse_args()
    if not MODEL_PATH.is_file():
        parser.error(f'FaceLandmarker model not found: {MODEL_PATH}')
    files = sorted(args.input_dir.glob('*.mp4'))
    if not files:
        parser.error(f'No MP4 video in: {args.input_dir}')
    args.output_dir.mkdir(parents=True, exist_ok=True)

    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_faces=1,
        output_facial_transformation_matrixes=True,
    )
    reports = []
    for video in files:
        print(f'Processing: {video.name}', flush=True)
        output = args.output_dir / f'{video.stem}.csv'
        try:
            # New landmarker per video resets internal video tracking state.
            with mp.tasks.vision.FaceLandmarker.create_from_options(options) as detector:
                report = extract_one(video, output, detector, args.max_frames)
            reports.append(report)
            print(f"  DONE: {report['processed_frames']} frames, face {report['face_valid_pct']}%", flush=True)
        except Exception as exc:
            reports.append({'video_id': video.name, 'error': f'{type(exc).__name__}: {exc}'})
            print(f'  FAILED: {exc}', flush=True)

    with (args.output_dir / 'extraction_report.json').open('w', encoding='utf-8') as stream:
        json.dump(reports, stream, indent=2, ensure_ascii=False)
    print('\nReport:', args.output_dir / 'extraction_report.json')
    print('Processed:', len(reports), 'video(s)')
    if any('error' in row for row in reports):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
