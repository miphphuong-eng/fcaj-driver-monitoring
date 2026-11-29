import logging
from datetime import datetime, timezone
from contextlib import asynccontextmanager
import torch
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import cors_origins, project_path
from backend.app.services.mobilenet_service import MobileNetService
from backend.app.services.mediapipe_service import MediaPipeService
from backend.app.services.head_pose_service import HeadPoseService
from backend.app.services.feature_logger_service import FeatureLoggerService
from backend.app.services.driver_state_engine import DriverStateEngine
from src.pipeline.eye_roi_preprocessor_v2 import EyeROIPreprocessorV2

from backend.app.api.inference import router as inference_router
from backend.app.api.auth import router as auth_router, start_cloud_otp_relay_worker
from backend.app.api.events import router as events_router, start_aws_event_retry_worker


APP_VERSION = "0.6.0"
log = logging.getLogger("uvicorn.error")

@asynccontextmanager
async def lifespan(app: FastAPI):
    startup_event()
    try:
        yield
    finally:
        shutdown_event()


app = FastAPI(
    title="FCAJ Driver Monitoring API",
    description=(
        "Driver drowsiness and distraction monitoring using "
        "MediaPipe, MobileNetV3, Head Pose Estimation and temporal feature logging."
    ),
    version=APP_VERSION,
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_origin_regex=r"^https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_private_network_access_header(request, call_next):
    response = await call_next(request)
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


app.state.mobilenet_service = MobileNetService(
    model_path=project_path("FCAJ_MOBILENET_PATH", "models/pretrained/safedrive/mobilenet_webcam.pth"),
)
app.state.mediapipe_service = MediaPipeService(
    model_path=project_path("FCAJ_MEDIAPIPE_PATH", "models/mediapipe/face_landmarker.task"),
)
app.state.eye_roi_preprocessor = EyeROIPreprocessorV2()
app.state.head_pose_service = HeadPoseService(
    calibration_frames=25,
    calibration_path=project_path("FCAJ_CALIBRATION_PATH", "data/calibration/head_pose.json"),
)
app.state.feature_logger_service = FeatureLoggerService(
    output_dir=project_path("FCAJ_FEATURE_DIR", "data/features"),
)
app.state.driver_state_engine = DriverStateEngine()


def startup_event():
    start_cloud_otp_relay_worker()
    start_aws_event_retry_worker()
    for name, service in (
        ("MobileNetV3-Small", app.state.mobilenet_service),
        ("MediaPipe Face Landmarker", app.state.mediapipe_service),
    ):
        try:
            service.load()
            log.info("%s loaded", name)
        except Exception as exc:
            service.error = str(exc)
            log.exception("%s failed to load", name)


def shutdown_event():
    for name, service in (
        ("Feature Logger", app.state.feature_logger_service),
        ("MediaPipe", app.state.mediapipe_service),
        ("MobileNet", app.state.mobilenet_service),
    ):
        close = getattr(service, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                log.exception("%s cleanup failed", name)


app.include_router(inference_router)
app.include_router(auth_router)
app.include_router(events_router)
app.include_router(events_router, prefix="/api/v1")


@app.get("/")
def root():
    return {
        "project": "FCAJ",
        "status": "running",
        "version": APP_VERSION,
        "message": "FCAJ Backend is ready",
        "docs": "/docs",
    }


@app.get("/health")
def health():
    return {
        "status": "ok",
        "backend": "running",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/v1/system")
def system_info():
    cuda_available = torch.cuda.is_available()
    mobilenet = app.state.mobilenet_service
    mediapipe = app.state.mediapipe_service
    head_pose = app.state.head_pose_service
    feature_logger = app.state.feature_logger_service
    driver_state = app.state.driver_state_engine

    return {
        "project": "FCAJ",
        "version": APP_VERSION,
        "pytorch": torch.__version__,
        "cuda_available": cuda_available,
        "device": "cuda" if cuda_available else "cpu",
        "gpu": (
            torch.cuda.get_device_name(0) if cuda_available else None
        ),
        "models": {
            "mobilenet": "loaded" if mobilenet.loaded else "not_loaded",
            "mediapipe": "loaded" if mediapipe.loaded else "not_loaded",
            "yolo": "not_loaded",
        },
        "services": {
            "head_pose": head_pose.get_status(),
            "feature_logger": feature_logger.get_status(),
            "driver_state": driver_state.get_status(),
        },
    }


