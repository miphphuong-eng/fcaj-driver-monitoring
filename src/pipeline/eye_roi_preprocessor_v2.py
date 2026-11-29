
"""
FCAJ - Eye ROI Preprocessor V2

Purpose:
    1. Extract eye ROI using MediaPipe landmarks.
    2. Compare legacy and tighter crop strategies.
    3. Optionally align eye orientation.
    4. Optionally improve local contrast using CLAHE.
    5. Return grayscale 64x64 float32 images in [0, 1].

IMPORTANT:
    This module does not modify the existing Feature Extractor.
    MobileNet RGB conversion and ImageNet normalization remain
    inside mobilenet_inference.py.
"""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class EyeROIConfig:

    target_size: int = 64
    min_eye_width: float = 8.0
    min_crop_size: int = 40

    clahe_clip_limit: float = 2.0
    clahe_grid_size: tuple = (8, 8)


class EyeROIPreprocessorV2:

    def __init__(self, config=None):

        self.config = config or EyeROIConfig()

        self.clahe = cv2.createCLAHE(
            clipLimit=self.config.clahe_clip_limit,
            tileGridSize=self.config.clahe_grid_size
        )

    def _validate_inputs(self, frame, eye_points):

        if frame is None or frame.size == 0:
            raise ValueError("Input frame is empty.")

        points = np.asarray(
            eye_points,
            dtype=np.float32
        )

        if points.shape != (6, 2):
            raise ValueError(
                "eye_points must have shape (6, 2)."
            )

        if not np.isfinite(points).all():
            raise ValueError(
                "Eye landmarks contain invalid coordinates."
            )

        eye_width = float(
            np.max(points[:, 0])
            - np.min(points[:, 0])
        )

        if eye_width < self.config.min_eye_width:
            return None

        return points, eye_width

    def _align_eye(self, frame, points):

        # First point: outer eye corner
        # Fourth point: inner eye corner

        outer = points[0]
        inner = points[3]

        dx = inner[0] - outer[0]
        dy = inner[1] - outer[1]

        angle = np.degrees(
            np.arctan2(dy, dx)
        )

        # Avoid rotating the eye by 180 degrees.
        if angle > 90:
            angle -= 180

        elif angle < -90:
            angle += 180

        height, width = frame.shape[:2]

        center_x = float(np.mean(points[:, 0]))
        center_y = float(np.mean(points[:, 1]))

        matrix = cv2.getRotationMatrix2D(
            (center_x, center_y),
            float(angle),
            1.0
        )

        aligned = cv2.warpAffine(
            frame,
            matrix,
            (width, height),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE
        )

        return aligned

    def _crop_eye(
        self,
        frame,
        points,
        crop_scale=2.5,
        align=False
    ):

        validated = self._validate_inputs(
            frame,
            points
        )

        if validated is None:
            return None

        points, eye_width = validated

        height, width = frame.shape[:2]

        center_x = float(
            np.mean(points[:, 0])
        )

        center_y = float(
            np.mean(points[:, 1])
        )

        working_frame = frame

        if align:

            working_frame = self._align_eye(
                frame,
                points
            )

        # Crop size is configurable.
        half_size = max(
            int(round(eye_width * crop_scale / 2)),
            self.config.min_crop_size // 2
        )

        x1 = int(round(center_x)) - half_size
        x2 = int(round(center_x)) + half_size

        y1 = int(round(center_y)) - half_size
        y2 = int(round(center_y)) + half_size

        # Calculate padding if crop exceeds frame boundaries.
        pad_left = max(0, -x1)
        pad_top = max(0, -y1)

        pad_right = max(0, x2 - width)
        pad_bottom = max(0, y2 - height)

        crop = working_frame[
            max(0, y1):min(height, y2),
            max(0, x1):min(width, x2)
        ]

        if crop.size == 0:
            return None

        # Keep ROI square even near frame boundaries.
        if any([
            pad_left,
            pad_top,
            pad_right,
            pad_bottom
        ]):

            crop = cv2.copyMakeBorder(
                crop,
                pad_top,
                pad_bottom,
                pad_left,
                pad_right,
                cv2.BORDER_REPLICATE
            )

        return crop

    def extract(
        self,
        frame,
        eye_points,
        crop_scale=2.5,
        align=False,
        apply_clahe=False
    ):

        crop = self._crop_eye(
            frame,
            eye_points,
            crop_scale=crop_scale,
            align=align
        )

        if crop is None:
            return None

        # Convert BGR to grayscale.
        gray = cv2.cvtColor(
            crop,
            cv2.COLOR_BGR2GRAY
        )

        # Resize to the original model's input format.
        resized = cv2.resize(
            gray,
            (
                self.config.target_size,
                self.config.target_size
            ),
            interpolation=cv2.INTER_AREA
        )

        # Optional local contrast enhancement.
        if apply_clahe:

            resized = self.clahe.apply(
                resized
            )

        # Keep original grayscale input convention.
        return (
            resized.astype(np.float32) / 255.0
        )

    def extract_variants(self, frame, eye_points):

        return {

            # Original SafeDrive-style crop.
            "baseline": self.extract(
                frame,
                eye_points,
                crop_scale=2.5,
                align=False,
                apply_clahe=False
            ),

            # Tighter eye crop.
            "tight": self.extract(
                frame,
                eye_points,
                crop_scale=1.8,
                align=False,
                apply_clahe=False
            ),

            # Tighter crop with local contrast enhancement.
            "tight_clahe": self.extract(
                frame,
                eye_points,
                crop_scale=1.8,
                align=False,
                apply_clahe=True
            ),

            # Tighter crop, aligned and enhanced.
            "aligned_clahe": self.extract(
                frame,
                eye_points,
                crop_scale=1.8,
                align=True,
                apply_clahe=True
            )
        }


# ============================================================
# MODULE SELF TEST
# ============================================================

if __name__ == "__main__":

    print("=" * 55)
    print("FCAJ Eye ROI Preprocessor V2")
    print("=" * 55)

    processor = EyeROIPreprocessorV2()

    # Synthetic frame for testing module functionality.
    dummy_frame = np.full(
        (480, 640, 3),
        120,
        dtype=np.uint8
    )

    # Six example eye landmark coordinates.
    dummy_points = np.array([
        [250, 200],
        [260, 192],
        [275, 192],
        [290, 200],
        [275, 208],
        [260, 208]
    ], dtype=np.float32)

    variants = processor.extract_variants(
        dummy_frame,
        dummy_points
    )

    for name, roi in variants.items():

        if roi is None:
            print(f"{name}: FAILED")
            continue

        print(
            f"{name}: "
            f"shape={roi.shape}, "
            f"dtype={roi.dtype}, "
            f"range=[{roi.min():.3f}, {roi.max():.3f}]"
        )

        assert roi.shape == (64, 64)
        assert roi.dtype == np.float32
        assert roi.min() >= 0.0
        assert roi.max() <= 1.0

    print("\nModule test completed successfully!")
