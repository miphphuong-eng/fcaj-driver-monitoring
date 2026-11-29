from pathlib import Path
from threading import Lock

import cv2
import mediapipe as mp


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MODEL_PATH = PROJECT_ROOT / "models" / "mediapipe" / "face_landmarker.task"


class MediaPipeService:
    def __init__(self, model_path=None):
        self.model_path = Path(model_path or DEFAULT_MODEL_PATH)
        self.landmarker = None
        self.loaded = False
        self.error = None
        self._lock = Lock()

    def load(self):
        with self._lock:
            if self.loaded:
                return
            try:
                if not self.model_path.is_file():
                    raise FileNotFoundError(f"MediaPipe checkpoint not found: {self.model_path}")
                options = mp.tasks.vision.FaceLandmarkerOptions(
                    base_options=mp.tasks.BaseOptions(model_asset_path=str(self.model_path)),
                    running_mode=mp.tasks.vision.RunningMode.IMAGE,
                    num_faces=1,
                    output_facial_transformation_matrixes=True,
                )
                self.landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)
                self.loaded = True
                self.error = None
            except Exception as exc:
                self.error = str(exc)
                raise

    def detect(self, frame):
        with self._lock:
            if not self.loaded or self.landmarker is None:
                raise RuntimeError("MediaPipe model has not been loaded.")
            if frame is None or frame.size == 0:
                raise ValueError("Input frame is empty.")
            height, width = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self.landmarker.detect(mp_image)

        face_count = len(result.face_landmarks)

        if face_count == 0:
            return {
                "face_detected": False,
                "face_count": 0,
                "landmarks": None,
                "facial_transformation_matrix": None,
                "width": width,
                "height": height,
            }

        matrices = getattr(
            result,
            "facial_transformation_matrixes",
            None
        )

        transformation_matrix = None
        if matrices is not None and len(matrices) > 0:
            transformation_matrix = matrices[0]
            if hasattr(transformation_matrix, "tolist"):
                transformation_matrix = transformation_matrix.tolist()

        return {
            "face_detected": True,
            "face_count": face_count,
            "landmarks": result.face_landmarks[0],
            "facial_transformation_matrix": transformation_matrix,
            "width": width,
            "height": height,
        }

    def get_status(self):
        return {
            "name": "MediaPipe Face Landmarker",
            "loaded": self.loaded,
            "checkpoint": str(self.model_path),
            "checkpoint_exists": self.model_path.is_file(),
            "running_mode": "IMAGE",
            "facial_transformation_matrices": True,
            "error": self.error,
        }

    def close(self):
        with self._lock:
            landmarker = self.landmarker
            self.landmarker = None
            self.loaded = False
            if landmarker is not None:
                landmarker.close()
