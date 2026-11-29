import csv
import logging
import os
import tempfile
import time
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
from fastapi import APIRouter, UploadFile, File, HTTPException, Request, Query
from starlette.concurrency import run_in_threadpool

from backend.app.services.feature_logger_service import FeatureLoggerService
from backend.app.services.driver_state_engine import DriverStateEngine
from backend.app.services.frame_analysis import FRAME_MODELS, analyze_frame, feature_log_payload
from backend.app.services.session_summary import summarize_session


router = APIRouter(prefix="/api/v1", tags=["AI Inference"])

log = logging.getLogger(__name__)
# A process serves one live stream. Serialize its inference and reset operations.
live_frame_lock = Lock()
MAX_UPLOAD_SIZE = 10 * 1024 * 1024


# ==========================================
# COMMON HELPERS
# ==========================================

async def read_uploaded_image(file: UploadFile):
    content = await file.read(MAX_UPLOAD_SIZE + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=413, detail="Image exceeds 10 MB.")
    return content, np.frombuffer(content, dtype=np.uint8)


def append_feature_log(request, payload):
    logger = getattr(request.app.state, "feature_logger_service", None)
    if logger is None:
        return {"active": False, "logged": False, "message": "Logger unavailable."}
    try:
        return logger.append_frame(payload)
    except Exception as exc:
        # A logging failure should not turn a valid inference into an HTTP 500.
        log.exception("Feature logging failed")
        return {"active": True, "logged": False, "error": str(exc)}


# ==========================================
# MODEL STATUS
# ==========================================

@router.get("/models")
def get_models(request: Request):
    mobilenet = request.app.state.mobilenet_service
    mediapipe = request.app.state.mediapipe_service
    head_pose = request.app.state.head_pose_service
    feature_logger = request.app.state.feature_logger_service
    driver_state = request.app.state.driver_state_engine
    return {
        "project": "FCAJ",
        "models": {
            "mobilenet": mobilenet.get_status(),
            "mediapipe": {
                "loaded": bool(mediapipe.loaded),
                "status": "loaded" if mediapipe.loaded else "not_loaded",
            },
            "head_pose": head_pose.get_status(),
            "facial_features": {
                "available": True,
                "features": ["ear_left", "ear_right", "ear", "mar"],
                "source": "MediaPipe Face Landmarks",
            },
            "yolo": {"loaded": False, "status": "not_in_project_scope"},
        },
        "services": {
            "feature_logger": feature_logger.get_status(),
            "driver_state": driver_state.get_status(),
        },
    }


# ==========================================
# FEATURE LOGGER SESSION API
# ==========================================

@router.post("/logging/session/start")
def start_feature_logging(request: Request):
    try:
        status = request.app.state.feature_logger_service.start_session()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {
        "success": True,
        "message": "Feature logging started. /inference/frame requests will be recorded.",
        "session": status,
    }


@router.post("/logging/session/stop")
def stop_feature_logging(request: Request):
    status = request.app.state.feature_logger_service.stop_session()
    return {
        "success": True,
        "message": "Feature logging stopped.",
        "session": status,
    }


@router.get("/logging/session/status")
def get_feature_logging_status(request: Request):
    return request.app.state.feature_logger_service.get_status()


@router.get("/logging/session/summary")
def get_feature_logging_summary(request: Request):
    try:
        return summarize_session(request.app.state.feature_logger_service.get_status())
    except (OSError, ValueError, csv.Error) as exc:
        log.exception("Feature session summary unavailable")
        raise HTTPException(status_code=503, detail="Feature session summary is unavailable.") from exc


# ==========================================
# SINGLE EYE ROI INFERENCE
# ==========================================

@router.post("/inference/eye")
async def predict_eye(request: Request, file: UploadFile = File(...)):
    service = request.app.state.mobilenet_service
    if not service.loaded:
        raise HTTPException(status_code=503, detail="MobileNet model is not loaded.")

    _, image_array = await read_uploaded_image(file)
    return await run_in_threadpool(infer_eye_image, service, image_array, file.filename)


def infer_eye_image(service, image_array, filename):
    frame = cv2.imdecode(image_array, cv2.IMREAD_UNCHANGED)
    if frame is None:
        raise HTTPException(status_code=400, detail="Invalid image file.")
    if frame.dtype not in (np.uint8, np.uint16):
        raise HTTPException(status_code=400, detail="Eye images must use unsigned 8-bit or 16-bit pixels.")

    original_height, original_width = frame.shape[:2]
    if frame.ndim == 2:
        gray = frame
    elif frame.shape[2] == 4:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
    else:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    roi = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
    roi = roi.astype(np.float32) / float(np.iinfo(roi.dtype).max)

    try:
        result = service.predict(roi)
    except Exception as exc:
        log.exception("Eye inference failed")
        raise HTTPException(status_code=500, detail="Eye inference failed.") from exc

    return {
        "success": True,
        "model": "MobileNetV3-Small",
        "input": {
            "filename": filename,
            "original_width": original_width,
            "original_height": original_height,
            "roi_width": 64,
            "roi_height": 64,
            "format": "grayscale",
            "normalization": "0_to_1",
        },
        "prediction": {
            "class_id": result["class_id"],
            "class_name": result["class_name"],
            "probabilities": result["probabilities"],
            "closed_prob": result["closed_prob"],
        },
        "performance": {
            "inference_ms": result["inference_ms"],
            "device": result["device"],
        },
    }


# ==========================================
# HEAD POSE CALIBRATION API
# ==========================================

@router.post("/head-pose/calibration/start")
def start_head_pose_calibration(request: Request):
    service = request.app.state.head_pose_service
    with live_frame_lock:
        status = service.start_calibration()
    return {
        "success": True,
        "message": (
            "Head Pose calibration started. "
            "Send 25 valid face frames while looking straight."
        ),
        "calibration": status,
    }


@router.post("/head-pose/calibration/reset")
def reset_head_pose_calibration(request: Request):
    service = request.app.state.head_pose_service
    with live_frame_lock:
        status = service.reset_calibration()
    return {
        "success": True,
        "message": "Head Pose calibration reset.",
        "calibration": status,
    }


@router.get("/head-pose/status")
def get_head_pose_status(request: Request):
    return request.app.state.head_pose_service.get_status()


# ==========================================
# DRIVER STATE ENGINE SESSION API
# ==========================================

@router.get("/driver-state/status")
def get_driver_state_status(request: Request):
    """Return the current temporal state for the configured camera stream."""
    return request.app.state.driver_state_engine.get_status()


@router.post("/driver-state/reset")
def reset_driver_state(request: Request):
    """Reset temporal evidence without changing Head Pose calibration."""
    engine = request.app.state.driver_state_engine
    with live_frame_lock:
        engine.reset()
        status = engine.get_status()
    return {
        "success": True,
        "message": "Driver State Engine temporal state reset. Head Pose calibration was kept.",
        "driver_state": status,
    }


# ==========================================
# FRAME INFERENCE + OPTIONAL FEATURE LOGGING
# ==========================================

@router.post("/inference/frame")
async def predict_frame(request: Request, file: UploadFile = File(...)):
    state = request.app.state
    if not state.mobilenet_service.loaded:
        raise HTTPException(status_code=503, detail="MobileNet model is not loaded.")
    if not state.mediapipe_service.loaded:
        raise HTTPException(status_code=503, detail="MediaPipe model is not loaded.")

    _, image_array = await read_uploaded_image(file)
    return await run_in_threadpool(infer_live_image, request, image_array)


def infer_live_image(request, image_array):
    frame = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="Invalid image file.")

    state = request.app.state
    try:
        with live_frame_lock:
            response = analyze_frame(
                frame, state.mediapipe_service, state.mobilenet_service,
                state.eye_roi_preprocessor, state.head_pose_service,
            )
            response["driver_state"] = state.driver_state_engine.update(response)
            response["logging"] = append_feature_log(request, feature_log_payload(response))
        return response
    except Exception as exc:
        log.exception("Frame inference failed")
        raise HTTPException(status_code=500, detail="Frame inference failed.") from exc


# ==========================================
# CONTINUOUS VIDEO FEATURE EXTRACTION
# ==========================================

MAX_VIDEO_UPLOAD_SIZE = 200 * 1024 * 1024  # 200 MB
MAX_VIDEO_PROCESSED_FRAMES = 18000          # safety cap: 10 min at 30 FPS
VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv", ".m4v", ".webm"}


def _save_video_upload(file: UploadFile) -> str:
    """Copy an uploaded video to a temporary file with a strict size limit."""
    suffix = Path(file.filename or "upload.mp4").suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        suffix = ".mp4"

    temp_path = None
    total_bytes = 0

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=suffix,
            prefix="fcaj_video_",
            delete=False,
        ) as temp_file:
            temp_path = temp_file.name

            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > MAX_VIDEO_UPLOAD_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="Video exceeds the 200 MB upload limit.",
                    )

                temp_file.write(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=400,
                detail="Uploaded video is empty.",
            )

        return temp_path

    except Exception:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        raise


@router.post("/inference/video")
def predict_video(
    request: Request,
    file: UploadFile = File(...),
    sample_every_n_frames: int = Query(
        1,
        ge=1,
        le=60,
        description="Process every Nth source frame. Use 1 to process every frame.",
    ),
    max_frames: int = Query(
        0,
        ge=0,
        le=MAX_VIDEO_PROCESSED_FRAMES,
        description="Maximum processed frames; 0 means process the whole video.",
    ),
):
    """
    Process a complete video sequentially and save frame-level FCAJ features.

    The CSV timestamp_ms is based on the source video's timeline, not the
    speed at which the backend happens to process the frames.
    """
    mobilenet = request.app.state.mobilenet_service
    mediapipe = request.app.state.mediapipe_service
    processor = request.app.state.eye_roi_preprocessor
    head_pose = request.app.state.head_pose_service
    existing_logger = getattr(request.app.state, "feature_logger_service", None)
    # A video upload gets its own temporal engine so it cannot contaminate
    # the live webcam stream state.
    video_state_engine = DriverStateEngine()

    if not mobilenet.loaded:
        raise HTTPException(
            status_code=503,
            detail="MobileNet model is not loaded.",
        )
    if not mediapipe.loaded:
        raise HTTPException(
            status_code=503,
            detail="MediaPipe model is not loaded.",
        )
    if existing_logger is None:
        raise HTTPException(
            status_code=503,
            detail="Feature logger service is not initialized.",
        )

    temp_video_path = _save_video_upload(file)
    capture = None
    video_logger = None
    logger_started = False
    started_at = time.perf_counter()

    try:
        capture = cv2.VideoCapture(temp_video_path)
        if not capture.isOpened():
            raise HTTPException(
                status_code=400,
                detail=(
                    "OpenCV could not open this video. "
                    "Try MP4 (H.264) or AVI."
                ),
            )

        source_fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        fps_was_fallback = not np.isfinite(source_fps) or source_fps <= 0
        if fps_was_fallback:
            source_fps = 30.0

        metadata_frame_count = int(
            capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        )
        if (
            metadata_frame_count > 0
            and metadata_frame_count / source_fps > 600
        ):
            raise HTTPException(
                status_code=413,
                detail="Video duration exceeds the 10-minute processing limit.",
            )

        video_logger = FeatureLoggerService(
            output_dir=existing_logger.output_dir
        )
        session = video_logger.start_session()
        logger_started = True

        frames_read = 0
        frames_processed = 0
        frames_skipped = 0
        face_detected_frames = 0
        no_face_frames = 0
        pose_valid_frames = 0
        eye_inference_frames = 0
        driver_state_frame_counts = {
            "NORMAL": 0,
            "DROWSY_CANDIDATE": 0,
            "DISTRACTION_CANDIDATE": 0,
            "YAWNING_CANDIDATE": 0,
            "UNKNOWN": 0,
        }
        last_video_driver_state = None
        total_mediapipe_ms = 0.0
        total_mobilenet_ms = 0.0
        total_feature_ms = 0.0
        total_pose_ms = 0.0
        last_source_timestamp_ms = -1.0
        last_source_frame_index = -1

        while True:
            if max_frames and frames_processed >= max_frames:
                break
            if frames_processed >= MAX_VIDEO_PROCESSED_FRAMES:
                break

            ok, frame = capture.read()
            if not ok:
                break

            source_frame_index = frames_read
            frames_read += 1

            if source_frame_index % sample_every_n_frames != 0:
                frames_skipped += 1
                continue

            # Prefer the media timestamp reported by OpenCV. Fall back to
            # frame-index/FPS when the container does not expose a valid value.
            source_timestamp_ms = float(
                capture.get(cv2.CAP_PROP_POS_MSEC) or 0.0
            )
            if (
                not np.isfinite(source_timestamp_ms)
                or source_timestamp_ms < 0
                or (
                    source_timestamp_ms <= last_source_timestamp_ms
                    and source_frame_index > 0
                )
            ):
                source_timestamp_ms = (
                    source_frame_index / source_fps
                ) * 1000.0

            source_timestamp_ms = round(source_timestamp_ms, 3)
            if source_timestamp_ms <= last_source_timestamp_ms:
                source_timestamp_ms = round(
                    last_source_timestamp_ms + 0.001,
                    3,
                )

            last_source_timestamp_ms = source_timestamp_ms
            last_source_frame_index = source_frame_index
            if source_timestamp_ms > 600_000:
                raise HTTPException(status_code=413, detail="Video duration exceeds the 10-minute processing limit.")

            analysis = analyze_frame(frame, mediapipe, mobilenet, processor, head_pose, live=False)
            performance = analysis["performance"]
            total_mediapipe_ms += performance["mediapipe_ms"]
            total_mobilenet_ms += performance["mobilenet_ms"]
            total_feature_ms += performance["feature_extraction_ms"]
            total_pose_ms += performance["head_pose_ms"]
            face_detected_frames += int(analysis["face_detected"])
            no_face_frames += int(not analysis["face_detected"])
            pose_valid_frames += int(bool(analysis["head_pose"].get("pose_valid")))
            eye_inference_frames += int(any(
                item["status"] == "success" for item in (analysis["predictions"] or {}).values()
            ))

            last_video_driver_state = video_state_engine.update(
                analysis, timestamp_s=source_timestamp_ms / 1000.0,
            )
            analysis["driver_state"] = last_video_driver_state
            driver_state_frame_counts[last_video_driver_state["state"]] += 1
            video_logger.append_frame(feature_log_payload(
                analysis, timestamp_ms=source_timestamp_ms,
                source_timestamp_ms=source_timestamp_ms, source_frame_index=source_frame_index,
                source_fps=source_fps,
            ))
            frames_processed += 1

        if frames_processed == 0:
            raise HTTPException(
                status_code=400,
                detail="No video frames were processed.",
            )

        processing_seconds = time.perf_counter() - started_at
        video_duration_seconds = (
            metadata_frame_count / source_fps
            if metadata_frame_count > 0
            else (
                last_source_timestamp_ms / 1000.0
                if last_source_timestamp_ms >= 0
                else 0.0
            )
        )

        return {
            "success": True,
            "message": "Video processed. Frame-level features were saved to CSV.",
            "video": {
                "filename": file.filename,
                "width": int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
                "height": int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                "metadata_frame_count": metadata_frame_count,
                "frames_read": frames_read,
                "frames_processed": frames_processed,
                "frames_skipped": frames_skipped,
                "source_fps": round(source_fps, 3),
                "fps_was_fallback": fps_was_fallback,
                "sample_every_n_frames": sample_every_n_frames,
                "effective_sampling_fps": round(
                    source_fps / sample_every_n_frames,
                    3,
                ),
                "duration_seconds": round(video_duration_seconds, 3),
            },
            "analysis_input": {
                "face_detected_frames": face_detected_frames,
                "no_face_frames": no_face_frames,
                "pose_valid_frames": pose_valid_frames,
                "eye_inference_frames": eye_inference_frames,
            },
            "driver_state_analysis": {
                "mode": "experimental_temporal_candidates",
                "state_frame_counts": driver_state_frame_counts,
                "last_state": (
                    last_video_driver_state.get("state")
                    if last_video_driver_state else None
                ),
                "engine_status": video_state_engine.get_status(),
                "note": (
                    "Candidate states only. Validate thresholds against "
                    "frame-level ground-truth annotations before operational use."
                ),
            },
            "models": FRAME_MODELS,
            "performance": {
                "processing_seconds": round(processing_seconds, 3),
                "processing_fps": round(
                    frames_processed / processing_seconds,
                    3,
                ) if processing_seconds > 0 else 0.0,
                "average_mediapipe_ms": round(
                    total_mediapipe_ms / frames_processed,
                    3,
                ),
                "average_mobilenet_ms": round(
                    total_mobilenet_ms / frames_processed,
                    3,
                ),
                "average_feature_extraction_ms": round(
                    total_feature_ms / frames_processed,
                    3,
                ),
                "average_head_pose_ms": round(
                    total_pose_ms / frames_processed,
                    3,
                ),
            },
            "logging": {
                "session_id": session.get("session_id"),
                "frames_logged": video_logger.get_status()["frames_logged"],
                "output_file": video_logger.get_status()["output_file"],
                "output_directory": video_logger.get_status()["output_directory"],
                "timestamp_basis": "source_video_timeline",
            },
            "next_step": (
                "Run src/analysis/temporal_analysis.py with the returned CSV path."
            ),
        }

    except HTTPException:
        raise
    except Exception as exc:
        log.exception("Video inference failed")
        raise HTTPException(status_code=500, detail="Video inference failed.") from exc
    finally:
        if capture is not None:
            try:
                capture.release()
            except Exception:
                log.exception("Video decoder cleanup failed")

        if logger_started and video_logger is not None:
            try:
                video_logger.stop_session()
            except Exception:
                log.exception("Video CSV cleanup failed")

        if temp_video_path and os.path.exists(temp_video_path):
            try:
                os.remove(temp_video_path)
            except OSError:
                log.exception("Temporary video cleanup failed")

        try:
            file.file.close()
        except Exception:
            log.exception("Uploaded video cleanup failed")
