"""Shared frame-level detection, independent of HTTP and temporal sessions."""

import time

import numpy as np


LEFT_EYE = (362, 385, 387, 263, 373, 380)
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
MOUTH = (78, 13, 14, 308)
FRAME_MODELS = {
    "face_detection": "MediaPipe Face Landmarker",
    "eye_classification": "MobileNetV3-Small",
    "head_pose": "Head Pose Estimation",
    "facial_features": "EAR + MAR",
    "driver_state": "FCAJ Driver State Engine",
}


def landmark_point(landmarks, index, width, height):
    try:
        point = landmarks[index]
        coordinates = np.array((point.x * width, point.y * height), dtype=np.float64)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return None
    return coordinates if np.isfinite(coordinates).all() else None


def calculate_eye_aspect_ratio(landmarks, indices, width, height):
    if len(indices) != 6:
        return None
    points = [
        landmark_point(landmarks, i, width, height) for i in indices
    ]
    if any(point is None for point in points):
        return None
    p1, p2, p3, p4, p5, p6 = points
    horizontal = np.linalg.norm(p1 - p4)
    if horizontal < 1e-6:
        return None
    ear = (
        np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)
    ) / (2.0 * horizontal)
    return float(ear) if np.isfinite(ear) else None


def calculate_mouth_aspect_ratio(landmarks, width, height):
    points = [
        landmark_point(landmarks, i, width, height) for i in MOUTH
    ]
    if any(point is None for point in points):
        return None
    left, upper, lower, right = points
    mouth_width = np.linalg.norm(left - right)
    if mouth_width < 1e-6:
        return None
    mar = np.linalg.norm(upper - lower) / mouth_width
    return float(mar) if np.isfinite(mar) else None


def extract_facial_features(landmarks, width, height):
    ear_left = calculate_eye_aspect_ratio(landmarks, LEFT_EYE, width, height)
    ear_right = calculate_eye_aspect_ratio(landmarks, RIGHT_EYE, width, height)
    mar = calculate_mouth_aspect_ratio(landmarks, width, height)
    ear = (
        (ear_left + ear_right) / 2.0
        if ear_left is not None and ear_right is not None
        else None
    )
    return {
        "status": "success" if any(value is not None for value in (ear_left, ear_right, mar)) else "unavailable",
        "ear_left": round(ear_left, 6) if ear_left is not None else None,
        "ear_right": round(ear_right, 6) if ear_right is not None else None,
        "ear": round(ear, 6) if ear is not None else None,
        "mar": round(mar, 6) if mar is not None else None,
    }


def no_face_head_pose_response(head_pose_service):
    status = head_pose_service.get_status()
    return {
        "status": "no_face",
        "calibrated": status["calibrated"],
        "pose_valid": False,
        "pitch_deg": None,
        "yaw_deg": None,
        "roll_deg": None,
        "calibration": {
            "active": status["calibrating"],
            "samples_collected": status["samples_collected"],
            "required_frames": status["calibration_frames"],
        },
    }


def eye_log_fields(predictions, side):
    item = predictions.get(side, {})
    pred = item.get("prediction") or {}
    probs = pred.get("probabilities") or []

    def prob(index):
        try:
            return float(probs[index])
        except (IndexError, TypeError, ValueError):
            return None

    return {
        f"{side}_eye_class": pred.get("class_name"),
        f"{side}_eye_class_id": pred.get("class_id"),
        f"{side}_open_prob": prob(0),
        f"{side}_half_open_prob": prob(1),
        f"{side}_closed_prob": prob(2),
        f"{side}_roi_status": item.get("status", "missing"),
    }


def analyze_frame(frame, mediapipe, mobilenet, processor, head_pose, *, live=True):
    height, width = frame.shape[:2]
    started = time.perf_counter()
    face = mediapipe.detect(frame)
    performance = {
        "mediapipe_ms": (time.perf_counter() - started) * 1000,
        "feature_extraction_ms": 0.0,
        "mobilenet_ms": 0.0,
        "head_pose_ms": 0.0,
    }
    features = predictions = None
    pose = None
    face_detected = bool(face.get("face_detected"))
    if face_detected:
        landmarks = face.get("landmarks")
        feature_start = time.perf_counter()
        features = extract_facial_features(landmarks, width, height)
        performance["feature_extraction_ms"] = (time.perf_counter() - feature_start) * 1000

        pose_start = time.perf_counter()
        measure_pose = head_pose.process if live else head_pose.preview
        pose = measure_pose(face.get("facial_transformation_matrix"))
        performance["head_pose_ms"] = (time.perf_counter() - pose_start) * 1000

        predictions = {}
        eye_brightness_vals = []
        for side, indices in (("left", LEFT_EYE), ("right", RIGHT_EYE)):
            points = [landmark_point(landmarks, i, width, height) for i in indices]
            roi = None
            if all(point is not None for point in points):
                roi = processor.extract(
                    frame, np.asarray(points, dtype=np.float32),
                    crop_scale=2.5, align=False, apply_clahe=False,
                )
            if roi is None:
                predictions[side] = {"status": "roi_unavailable", "prediction": None}
                continue
            eye_brightness_vals.append(float(np.mean(roi)))
            result = mobilenet.predict(roi)
            performance["mobilenet_ms"] += result["inference_ms"]
            predictions[side] = {
                "status": "success",
                "input": {"width": 64, "height": 64, "format": "grayscale", "normalization": "0_to_1"},
                "prediction": {key: result[key] for key in ("class_id", "class_name", "probabilities", "closed_prob")},
                "performance": {"inference_ms": result["inference_ms"], "device": result["device"]},
            }

        # FA-08: Detect dark sunglasses / heavily tinted eyewear over the eye ROIs
        face_mean_luma = float(np.mean(frame)) / 255.0 if frame.size > 0 else 0.5
        avg_eye_luma = float(np.mean(eye_brightness_vals)) if eye_brightness_vals else face_mean_luma
        sunglasses_detected = bool(
            eye_brightness_vals
            and (avg_eye_luma < 0.19 or (face_mean_luma > 0.30 and avg_eye_luma < face_mean_luma * 0.48))
        )
        if features is not None:
            features["sunglasses_detected"] = sunglasses_detected
            features["eye_luma"] = round(avg_eye_luma, 3)
    else:
        pose = no_face_head_pose_response(head_pose)

    performance["total_ms"] = (time.perf_counter() - started) * 1000
    return {
        "success": True,
        "face_detected": face_detected,
        "face_count": int(face.get("face_count", int(face_detected))),
        "frame": {"width": width, "height": height},
        "models": dict(FRAME_MODELS),
        "predictions": predictions,
        "features": features,
        "head_pose": pose,
        "performance": {key: round(value, 3) for key, value in performance.items()},
    }


def feature_log_payload(frame, **source):
    pose = frame["head_pose"]
    payload = {
        **source,
        "face_valid": frame["face_detected"],
        "pose_valid": bool(pose.get("pose_valid")),
        "calibrated": bool(pose.get("calibrated")),
        "face_count": frame["face_count"],
        "driver_state": frame["driver_state"]["state"],
        **frame["performance"],
    }
    if frame["face_detected"]:
        payload.update({key: value for key, value in frame["features"].items() if key != "status"})
        payload.update({key: pose.get(key) for key in ("pitch_deg", "yaw_deg", "roll_deg")})
        for side in ("left", "right"):
            payload.update(eye_log_fields(frame["predictions"], side))
    return payload
