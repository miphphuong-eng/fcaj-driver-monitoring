
from pathlib import Path
import time
from threading import Lock

import torch

from src.models.mobilenet_inference import MobileNetEyeClassifier


# Project root
PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_MODEL_PATH = (
    PROJECT_ROOT
    / "models"
    / "pretrained"
    / "safedrive"
    / "mobilenet_webcam.pth"
)


class MobileNetService:

    def __init__(self, model_path=None):

        self.model_path = Path(
            model_path or DEFAULT_MODEL_PATH
        )

        self.classifier = None
        self.loaded = False
        self.error = None
        self._lock = Lock()

    def load(self):
        with self._lock:
            if self.loaded:
                return
            try:
                if not self.model_path.is_file():
                    raise FileNotFoundError(f"MobileNet checkpoint not found: {self.model_path}")
                self.classifier = MobileNetEyeClassifier(self.model_path)
                self.loaded = True
                self.error = None
            except Exception as exc:
                self.error = str(exc)
                raise

    def predict(self, roi):
        with self._lock:
            if not self.loaded or self.classifier is None:
                raise RuntimeError("MobileNet model has not been loaded.")
            device = self.classifier.device
            start = time.perf_counter()
            result = self.classifier.predict(roi)
            if device.type == "cuda":
                torch.cuda.synchronize(device)
            return {
                **result,
                "inference_ms": round((time.perf_counter() - start) * 1000, 3),
                "device": str(device),
            }

    def close(self):
        with self._lock:
            self.classifier = None
            self.loaded = False

    def get_status(self):
        classifier = self.classifier
        return {
            "name": "MobileNetV3-Small",
            "loaded": self.loaded,
            "checkpoint": str(self.model_path),
            "checkpoint_exists": self.model_path.is_file(),
            "device": (
                str(classifier.device)
                if classifier is not None
                else None
            ),
            "classes": MobileNetEyeClassifier.CLASS_NAMES,
            "error": self.error
        }
