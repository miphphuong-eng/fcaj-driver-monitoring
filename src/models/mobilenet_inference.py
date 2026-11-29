
from pathlib import Path

import cv2
import numpy as np
import torch

from torchvision.models import mobilenet_v3_small


class MobileNetEyeClassifier:

    CLASS_NAMES = ["Open", "Half-Open", "Closed"]

    IMAGENET_MEAN = np.array(
        [0.485, 0.456, 0.406],
        dtype=np.float32
    ).reshape(3, 1, 1)

    IMAGENET_STD = np.array(
        [0.229, 0.224, 0.225],
        dtype=np.float32
    ).reshape(3, 1, 1)

    def __init__(self, weights_path):

        self.device = torch.device(
            "cuda" if torch.cuda.is_available() else "cpu"
        )

        self.model = mobilenet_v3_small(
            weights=None,
            num_classes=3
        )

        state_dict = torch.load(
            weights_path,
            map_location="cpu",
            weights_only=True
        )

        self.model.load_state_dict(
            state_dict,
            strict=True
        )

        self.model.to(self.device)
        self.model.eval()

        print("MobileNetV3 loaded successfully")
        print("Device:", self.device)

    def preprocess(self, roi):

        # Input: grayscale 64x64, float32 [0,1]
        resized = cv2.resize(
            (roi * 255).astype(np.uint8),
            (224, 224)
        )

        # Replicate grayscale into 3 channels
        rgb = np.stack(
            [resized, resized, resized],
            axis=0
        )

        normalized = (
            rgb.astype(np.float32) / 255.0
            - self.IMAGENET_MEAN
        ) / self.IMAGENET_STD

        return torch.from_numpy(
            normalized
        ).unsqueeze(0).float().to(self.device)

    @torch.inference_mode()
    def predict(self, roi):

        tensor = self.preprocess(roi)

        logits = self.model(tensor)

        probabilities = torch.softmax(
            logits, dim=1
        )[0]

        class_id = int(
            probabilities.argmax().item()
        )

        return {
            "class_id": class_id,
            "class_name": self.CLASS_NAMES[class_id],
            "probabilities": probabilities.cpu().tolist(),
            "closed_prob": float(probabilities[2].item())
        }
