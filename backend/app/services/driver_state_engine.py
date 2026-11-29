"""
FCAJ Driver State Engine â€” experimental temporal rule engine v0.4.

Input schema: the current FCAJ /api/v1/inference/frame response.
This module creates behavior candidates; it is not a certified safety system.

v0.2 additions:
- Bilateral EAR low-state detection (uses ear_left AND ear_right).
- Sustained bilateral low-EAR duration.
- Rolling bilateral low-EAR ratio.
- Keeps existing MobileNet, bilateral EAR, and Head Pose temporal rules.
- Adds yawn event qualification, hysteresis, and per-session event counting.
- Separates sustained yawns from short mouth openings and the supplied
  talking/singing samples using provisional MAR/time thresholds.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class DriverStateConfig:
    # Time-based continuity, independent of nominal video FPS.
    max_sample_gap_s: float = 0.75

    # MobileNetV3 probability order: [Open, Half-Open, Closed].
    closed_probability_threshold: float = 0.60
    half_open_probability_threshold: float = 0.50

    # Existing MobileNet temporal rules.
    closed_eye_duration_s: float = 1.50
    half_open_duration_s: float = 999.0
    closure_window_s: float = 30.0
    closure_ratio_threshold: float = 0.99
    closure_min_observed_s: float = 30.0

    # Bilateral EAR rules.
    ear_low_threshold: float = 0.18
    ear_low_duration_s: float = 1.50
    ear_low_ratio_threshold: float = 0.99
    ear_low_min_observed_s: float = 30.0

    # Experimental yawn detection from sustained high MAR.
    yawn_mar_threshold: float = 0.50
    yawn_release_mar_threshold: float = 0.38
    yawn_duration_s: float = 0.75
    yawn_hand_occlusion_grace_s: float = 0.60

    # Head orientation relative to the user's calibrated neutral pose.
    distraction_yaw_deg: float = 19.5
    distraction_pitch_abs_deg: float = 11.5
    distraction_duration_s: float = 3.00
    distraction_pitch_duration_s: float = 0.55

    # FA-09: Grace duration to preserve active warning when hand covers mouth/face briefly.
    face_loss_grace_s: float = 1.50


class DriverStateEngine:
    """
    Call update() once per sequential frame response.

    States:
      NORMAL
      DROWSY_CANDIDATE
      DISTRACTION_CANDIDATE
      YAWNING_CANDIDATE
      UNKNOWN

    A single engine instance represents one camera stream. Do not share one
    instance across multiple independent drivers/sessions.
    """

    VERSION = "experimental-0.4"

    def __init__(self, config: DriverStateConfig | None = None):
        self.config = config or DriverStateConfig()
        self._lock = threading.RLock()
        self.reset()

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            result = float(value)
        except (TypeError, ValueError):
            return None
        if result != result or result in (float("inf"), float("-inf")):
            return None
        return result

    def reset(self) -> None:
        with getattr(self, "_lock", threading.RLock()):
            self._last_time: float | None = None

            # Rolling time windows store the previous sample's state.
            self._last_both_closed = False
            self._closed_segments = deque()
            self._last_both_ear_low = False
            self._ear_low_segments = deque()

            self._condition_starts: dict[str, float] = {}
            # Yawn event tracking. Count increments once when a continuous
            # high-MAR segment passes the minimum duration.
            self._yawn_signal_active = False
            self._yawn_start_time: float | None = None
            self._yawn_last_active_time: float | None = None
            self._yawn_peak_mar: float | None = None
            self._yawn_candidate_active = False
            self._yawn_event_count = 0
            self._yawn_events = deque(maxlen=100)
            self._last_yawn_event: dict | None = None

            self._frames_seen = 0
            self._gap_resets = 0
            self._last_state = "UNKNOWN"
            self._last_valid_result: dict | None = None
            self._last_valid_time: float | None = None
            self._last_yawn_candidate_time: float | None = None

    def _eye(self, response: dict, side: str) -> dict:
        item = (response.get("predictions") or {}).get(side) or {}
        pred = item.get("prediction") or {}
        probs = pred.get("probabilities") or []

        def prob(i: int) -> float | None:
            try:
                return self._number(probs[i])
            except (IndexError, TypeError):
                return None

        name = str(pred.get("class_name") or "").strip().lower()
        closed_prob = self._number(pred.get("closed_prob"))
        if closed_prob is None:
            closed_prob = prob(2)

        available = item.get("status") == "success" and bool(pred)
        is_closed = available and (
            name == "closed"
            or (
                closed_prob is not None
                and closed_prob >= self.config.closed_probability_threshold
            )
        )
        is_half = available and (
            name in {"half-open", "half_open", "half", "half open"}
            or (
                prob(1) is not None
                and prob(1) >= self.config.half_open_probability_threshold
            )
        )

        return {
            "available": bool(available),
            "closed": bool(is_closed),
            "half_open": bool(is_half and not is_closed),
            "class_name": name or None,
            "closed_prob": closed_prob,
        }

    def _duration(self, key: str, active: bool, now: float) -> float:
        if not active:
            self._condition_starts.pop(key, None)
            return 0.0
        self._condition_starts.setdefault(key, now)
        return max(0.0, now - self._condition_starts[key])

    def _clear_temporal(self) -> None:
        self._closed_segments.clear()
        self._ear_low_segments.clear()
        self._condition_starts.clear()
        self._last_both_closed = False
        self._last_both_ear_low = False

        # End an in-progress yawn segment at a data gap/face loss. Preserve
        # the session event count and the most recently qualified event.
        if self._yawn_candidate_active and self._last_yawn_event is not None:
            self._last_yawn_event["status"] = "INTERRUPTED"
        self._yawn_signal_active = False
        self._yawn_start_time = None
        self._yawn_last_active_time = None
        self._yawn_peak_mar = None
        self._yawn_candidate_active = False

    def _trim_segments(self, segments: deque, cutoff: float) -> None:
        while segments and segments[0][1] <= cutoff:
            segments.popleft()

        if segments and segments[0][0] < cutoff:
            start, end, active = segments[0]
            segments[0] = (cutoff, end, active)

    def _add_interval(self, now: float) -> None:
        if self._last_time is None:
            return

        dt = now - self._last_time
        if dt <= 0 or dt > self.config.max_sample_gap_s:
            self._clear_temporal()
            self._gap_resets += 1
            return

        self._closed_segments.append(
            (self._last_time, now, self._last_both_closed)
        )
        self._ear_low_segments.append(
            (self._last_time, now, self._last_both_ear_low)
        )

        cutoff = now - self.config.closure_window_s
        self._trim_segments(self._closed_segments, cutoff)
        self._trim_segments(self._ear_low_segments, cutoff)

    @staticmethod
    def _segment_ratio(
        segments: deque,
        now: float,
        window_s: float,
    ) -> tuple[float | None, float]:
        cutoff = now - window_s
        observed = active_time = 0.0

        for start, end, active in segments:
            duration = max(0.0, end - max(start, cutoff))
            observed += duration
            if active:
                active_time += duration

        if observed <= 0:
            return None, 0.0

        return active_time / observed, observed

    def _closure_ratio(self, now: float) -> tuple[float | None, float]:
        return self._segment_ratio(
            self._closed_segments,
            now,
            self.config.closure_window_s,
        )

    def _ear_low_ratio(self, now: float) -> tuple[float | None, float]:
        return self._segment_ratio(
            self._ear_low_segments,
            now,
            self.config.closure_window_s,
        )

    def _update_yawn(self, mar: float | None, now: float) -> tuple[bool, float, bool]:
        """Update one hysteresis-based yawn segment and count qualified events."""
        was_active = self._yawn_signal_active
        was_candidate = self._yawn_candidate_active

        if mar is None:
            active = False
        elif was_candidate:
            # Once opened into a yawn-like segment, use a lower release
            # threshold to avoid splitting one yawn because of small MAR dips.
            active = mar >= self.config.yawn_release_mar_threshold
        else:
            active = mar >= self.config.yawn_mar_threshold

        # FA-09: If the driver covers their mouth with their hand during an active yawn,
        # keep the yawn candidate alive during the hand-occlusion grace window (~1.6s).
        if not active and was_candidate and self._yawn_last_active_time is not None:
            if (now - self._yawn_last_active_time) <= self.config.yawn_hand_occlusion_grace_s:
                active = True

        if active:
            if not was_active:
                self._yawn_start_time = now
                self._yawn_peak_mar = mar
            elif mar is not None:
                self._yawn_peak_mar = (
                    mar if self._yawn_peak_mar is None
                    else max(self._yawn_peak_mar, mar)
                )

            self._yawn_last_active_time = now
            start_time = (
                self._yawn_start_time
                if self._yawn_start_time is not None else now
            )
            duration = max(0.0, now - start_time)
            candidate = duration >= self.config.yawn_duration_s

            if candidate and not self._yawn_candidate_active:
                self._yawn_event_count += 1
                self._yawn_candidate_active = True

            if self._yawn_candidate_active:
                event = {
                    "event_number": self._yawn_event_count,
                    "status": "ONGOING",
                    "start_s": round(start_time, 3),
                    "end_s": round(now, 3),
                    "duration_s": round(duration, 3),
                    "peak_mar": round(self._yawn_peak_mar or 0.0, 4),
                }
                if candidate and not was_candidate:
                    self._yawn_events.append(event)
                    self._last_yawn_event = self._yawn_events[-1]
                elif (
                    candidate
                    and self._yawn_events
                    and self._yawn_events[-1].get("event_number") == self._yawn_event_count
                ):
                    self._yawn_events[-1].update(event)
                    self._last_yawn_event = self._yawn_events[-1]
        else:
            duration = 0.0
            candidate = False
            if self._yawn_candidate_active and self._last_yawn_event is not None:
                self._last_yawn_event["status"] = "COMPLETED"
            self._yawn_start_time = None
            self._yawn_last_active_time = None
            self._yawn_peak_mar = None
            self._yawn_candidate_active = False

        self._yawn_signal_active = bool(active)
        return bool(active), round(duration, 3), bool(candidate)

    def update(
        self,
        frame_response: dict,
        timestamp_s: float | None = None,
    ) -> dict:
        """Process one current FCAJ frame response."""
        if not isinstance(frame_response, dict):
            raise TypeError("frame_response must be a dictionary")

        now = time.monotonic() if timestamp_s is None else float(timestamp_s)

        with self._lock:
            self._frames_seen += 1

            if not frame_response.get("face_detected", False):
                # FA-09: When a hand covers the mouth/face briefly (< 1.5s) while an alert candidate was active,
                # preserve the previous active candidate state instead of dropping immediately to UNKNOWN.
                if (
                    self._last_valid_result is not None
                    and self._last_valid_time is not None
                    and (now - self._last_valid_time) <= self.config.face_loss_grace_s
                    and self._last_state.endswith("_CANDIDATE")
                ):
                    held = dict(self._last_valid_result)
                    held["reasons"] = list(held.get("reasons", [])) + ["OCCLUSION_GRACE_HOLD"]
                    return held

                self._clear_temporal()
                self._last_time = now
                self._last_state = "UNKNOWN"
                return self._unknown("FACE_NOT_DETECTED")

            left = self._eye(frame_response, "left")
            right = self._eye(frame_response, "right")
            eyes_available = left["available"] and right["available"]

            both_closed = eyes_available and left["closed"] and right["closed"]
            both_half = (
                eyes_available
                and left["half_open"]
                and right["half_open"]
                and not both_closed
            )

            features = frame_response.get("features") or {}
            head = frame_response.get("head_pose") or {}
            sunglasses_detected = bool(features.get("sunglasses_detected", False))

            ear_left = self._number(features.get("ear_left"))
            ear_right = self._number(features.get("ear_right"))
            ear = self._number(features.get("ear"))
            mar = self._number(features.get("mar"))

            # FA-08: When dark sunglasses are worn, MobileNet ROI classification can be occluded by dark lenses.
            # Require geometric bilateral EAR confirmation or suppress false MobileNet closed-eye triggers.
            if sunglasses_detected and ear is not None and ear >= self.config.ear_low_threshold:
                both_closed = False
                both_half = False

            ear_available = ear_left is not None and ear_right is not None
            both_ear_low = (
                ear_available
                and ear_left < self.config.ear_low_threshold
                and ear_right < self.config.ear_low_threshold
            )

            pose_valid = (
                bool(head.get("pose_valid"))
                and bool(head.get("calibrated"))
            )
            pitch = self._number(head.get("pitch_deg")) if pose_valid else None
            yaw = self._number(head.get("yaw_deg")) if pose_valid else None
            roll = self._number(head.get("roll_deg")) if pose_valid else None

            # Add the interval using the previous frame's state.
            self._add_interval(now)

            closed_duration = self._duration(
                "both_closed", bool(both_closed), now
            )
            half_duration = self._duration(
                "both_half", bool(both_half), now
            )
            ear_low_duration = self._duration(
                "both_ear_low", bool(both_ear_low), now
            )

            # When the mouth is opening for a yawn (MAR >= 0.42), the lower jaw drops and artificially
            # shifts MediaPipe 3D pitch_deg! Suppress pitch distraction whenever mouth is open (MAR >= 0.42).
            mouth_open_for_yawn = mar is not None and mar >= 0.42

            yaw_away = (
                yaw is not None
                and abs(yaw) >= self.config.distraction_yaw_deg
            )
            pitch_away = (
                not mouth_open_for_yawn
                and pitch is not None
                and abs(pitch) >= self.config.distraction_pitch_abs_deg
            )
            yaw_duration = self._duration("yaw_away", yaw_away, now)
            pitch_duration = self._duration("pitch_away", pitch_away, now)

            # Only suppress MAR if head is turned sideways strongly (|yaw| >= 22 deg)
            head_turned_sideways = yaw is not None and abs(yaw) >= 22.0
            effective_mar = None if head_turned_sideways else mar
            yawn_mar_active, yawn_duration, yawn_candidate = self._update_yawn(
                effective_mar, now
            )

            closure_ratio, observed_s = self._closure_ratio(now)
            high_closure_ratio = (
                closure_ratio is not None
                and observed_s >= self.config.closure_min_observed_s
                and closure_ratio >= self.config.closure_ratio_threshold
            )

            ear_low_ratio, ear_observed_s = self._ear_low_ratio(now)
            high_ear_low_ratio = (
                ear_low_ratio is not None
                and ear_observed_s >= self.config.ear_low_min_observed_s
                and ear_low_ratio >= self.config.ear_low_ratio_threshold
            )

            drowsy_reasons = []

            if closed_duration >= self.config.closed_eye_duration_s and both_closed:
                drowsy_reasons.append("BOTH_EYES_CLOSED_SUSTAINED")

            if ear_low_duration >= self.config.ear_low_duration_s and both_ear_low:
                drowsy_reasons.append("BOTH_EAR_LOW_SUSTAINED")

            distraction_reasons = []

            if yaw_duration >= self.config.distraction_duration_s:
                distraction_reasons.append("HEAD_TURN_SUSTAINED")

            if pitch_duration >= self.config.distraction_pitch_duration_s:
                distraction_reasons.append("HEAD_PITCH_DEVIATION_SUSTAINED")

            # Priority: drowsiness > yawn (drowsiness) > distraction.
            if drowsy_reasons:
                state, reasons = "DROWSY_CANDIDATE", drowsy_reasons
            elif yawn_candidate:
                state, reasons = "YAWNING_CANDIDATE", [
                    "SUSTAINED_HIGH_MAR_AND_DURATION"
                ]
            elif distraction_reasons:
                state, reasons = "DISTRACTION_CANDIDATE", distraction_reasons
            elif not eyes_available and not pose_valid and not ear_available:
                state, reasons = "UNKNOWN", ["INSUFFICIENT_VALID_SIGNALS"]
            else:
                state, reasons = "NORMAL", ["NO_TEMPORAL_RULE_TRIGGERED"]

            self._last_time = now
            self._last_both_closed = bool(both_closed)
            self._last_both_ear_low = bool(both_ear_low)
            self._last_state = state

            result_payload = {
                "state": state,
                "is_candidate": state.endswith("_CANDIDATE"),
                "reasons": reasons,
                "signals": {
                    "eye_state": (
                        "CLOSED" if both_closed else
                        "HALF_OPEN" if both_half else
                        "OPEN_OR_MIXED" if eyes_available else "UNKNOWN"
                    ),
                    "ear_state": (
                        "BILATERAL_LOW" if both_ear_low else
                        "AVAILABLE_NOT_BILATERAL_LOW" if ear_available else
                        "UNKNOWN"
                    ),
                    "left_eye": left,
                    "right_eye": right,
                    "ear_left": ear_left,
                    "ear_right": ear_right,
                    "ear": ear,
                    "both_ear_low": bool(both_ear_low),
                    "mar": mar,
                    "yawn_mar_active": bool(yawn_mar_active),
                    "yawn_candidate": bool(yawn_candidate),
                    "yawn_event_count": self._yawn_event_count,
                    "yawn_event": (
                        dict(self._last_yawn_event)
                        if self._last_yawn_event is not None else None
                    ),
                    "yawn_events": [dict(event) for event in self._yawn_events],
                    "pose_valid": pose_valid,
                    "pitch_deg": pitch,
                    "yaw_deg": yaw,
                    "roll_deg": roll,
                },
                "temporal": {
                    "both_eyes_closed_s": round(closed_duration, 3),
                    "both_eyes_half_open_s": round(half_duration, 3),
                    "both_ear_low_s": round(ear_low_duration, 3),
                    "high_mar_duration_s": round(yawn_duration, 3),
                    "ear_low_ratio": (
                        round(ear_low_ratio, 4)
                        if ear_low_ratio is not None else None
                    ),
                    "ear_low_observed_s": round(ear_observed_s, 3),
                    "yaw_deviation_s": round(yaw_duration, 3),
                    "pitch_deviation_s": round(pitch_duration, 3),
                    "closure_ratio": (
                        round(closure_ratio, 4)
                        if closure_ratio is not None else None
                    ),
                    "closure_observed_s": round(observed_s, 3),
                },
                "coverage": {
                    "eyes_available": eyes_available,
                    "ear_available": ear_available,
                    "pose_available": pose_valid,
                    "partial": not (
                        eyes_available and ear_available and pose_valid
                    ),
                },
                "meta": {
                    "engine": "FCAJ Driver State Engine",
                    "version": self.VERSION,
                    "frames_seen": self._frames_seen,
                    "gap_resets": self._gap_resets,
                    "note": (
                        "Experimental temporal candidates only. Bilateral EAR "
                        "and high-MAR yawn thresholds are provisional and require "
                        "validation against labelled sessions and varied camera "
                        "conditions. Yawning is not by itself a drowsiness label."
                    ),
                },
            }
            self._last_valid_result = result_payload
            self._last_valid_time = now
            return result_payload

    def _unknown(self, reason: str) -> dict:
        return {
            "state": "UNKNOWN",
            "is_candidate": False,
            "reasons": [reason],
            "signals": {
                "eye_state": "UNKNOWN",
                "ear_state": "UNKNOWN",
                "ear_left": None,
                "ear_right": None,
                "ear": None,
                "both_ear_low": False,
                "mar": None,
                "yawn_mar_active": False,
                "yawn_candidate": False,
                "yawn_event_count": self._yawn_event_count,
                "yawn_event": (
                    dict(self._last_yawn_event)
                    if self._last_yawn_event is not None else None
                ),
                "yawn_events": [dict(event) for event in self._yawn_events],
                "pose_valid": False,
            },
            "temporal": {
                "both_eyes_closed_s": 0.0,
                "both_eyes_half_open_s": 0.0,
                "both_ear_low_s": 0.0,
                "high_mar_duration_s": 0.0,
                "ear_low_ratio": None,
                "ear_low_observed_s": 0.0,
                "yaw_deviation_s": 0.0,
                "pitch_deviation_s": 0.0,
                "closure_ratio": None,
                "closure_observed_s": 0.0,
            },
            "coverage": {
                "eyes_available": False,
                "ear_available": False,
                "pose_available": False,
                "partial": True,
            },
            "meta": {
                "engine": "FCAJ Driver State Engine",
                "version": self.VERSION,
                "frames_seen": self._frames_seen,
                "gap_resets": self._gap_resets,
                "note": "No valid face frame; no behavior inference made.",
            },
        }

    def get_status(self) -> dict:
        with self._lock:
            return {
                "name": "FCAJ Driver State Engine",
                "version": self.VERSION,
                "state": self._last_state,
                "frames_seen": self._frames_seen,
                "gap_resets": self._gap_resets,
                "config": asdict(self.config),
                "yawn_event_count": self._yawn_event_count,
                "last_yawn_event": (
                    dict(self._last_yawn_event)
                    if self._last_yawn_event is not None else None
                ),
                "yawn_events": [dict(event) for event in self._yawn_events],
                "mode": "candidate_only_no_audio_alerts",
            }

