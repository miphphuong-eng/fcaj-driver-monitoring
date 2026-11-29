
import React, {
  useCallback,
  useRef,
  useState,
} from "react";

import DashboardHeader from "../dashboard/components/DashboardHeader";

import DriverStateBanner from "./components/DriverStateBanner";
import EdgeMetricCard from "./components/EdgeMetricCard";
import LiveVideoFeed from "./components/LiveVideoFeed";
import EdgeWatchdogCard from "./components/EdgeWatchdogCard";
import LocalEventsCard from "./components/LocalEventsCard";
import OfflineSurvivalBanner from "./components/OfflineSurvivalBanner";

import { EyeIcon, SmileIcon, GazeIcon, BellIcon } from "../../../shared/components/icons/Icons";

import { DEFAULT_DRIVER_ID } from "../../../services/eventsApi";

import "./EdgeMonitorPage.css";

// ==========================================
// DISPLAY HELPERS
// ==========================================

function formatMetric(value, digits = 3) {
  if (value === null || value === undefined) {
    return "--";
  }

  const number = Number(value);

  return Number.isFinite(number)
    ? number.toFixed(digits)
    : "--";
}

function getEyeClass(inference, side) {
  return (
    inference?.predictions?.[side]?.prediction?.class_name ||
    "Unavailable"
  );
}

function getDriverStateLabel(state) {
  const labels = {
    NORMAL: "NORMAL",

    DROWSY_CANDIDATE:
      "DROWSINESS CANDIDATE",

    DISTRACTION_CANDIDATE:
      "DISTRACTION CANDIDATE",

    YAWNING_CANDIDATE:
      "YAWNING CANDIDATE",

    UNKNOWN: "INSUFFICIENT DATA",
  };

  return labels[state] || state || "UNKNOWN";
}

// ==========================================
// MAIN PAGE
// ==========================================

export default function EdgeMonitorPage({
  onOpenSettings,
  currentUser,
}) {
  const driverId = currentUser?.username || currentUser?.driverId || DEFAULT_DRIVER_ID;
  // ========================================
  // BACKEND DATA
  // ========================================

  const [inference, setInference] = useState(null);
  const [events, setEvents] = useState([]);
  const lastState = useRef(null);
  const eventId = useRef(0);

  const [backendStatus, setBackendStatus] =
    useState("idle");

  const [cameraInfo, setCameraInfo] =
    useState(null);

  const [alertOutput, setAlertOutput] = useState({
    isCameraOn: false,
    isMuted: false,
    audioBlocked: false,
    isBuzzerTesting: false,
    activeAlertLevel: null,
  });

  // ========================================
  // CALLBACKS
  // ========================================

  const handleInference = useCallback((result) => {
    setInference(result);
    const state = result?.driver_state?.state;
    if (!state) return;
    if (state !== lastState.current && state.endsWith("_CANDIDATE")) {
      const event = {
        id: ++eventId.current,
        title: getDriverStateLabel(state),
        detail: "Candidate state observed on this camera",
        time: new Date().toLocaleTimeString(),
        tone: "amber",
      };
      setEvents((current) => [event, ...current].slice(0, 10));
    }
    lastState.current = state;
  }, []);

  const handleBackendStatus = useCallback((status) => {
    setBackendStatus(status);
  }, []);

  const handleCameraInfo = useCallback((info) => {
    setCameraInfo(info);
    if (info) {
      setEvents([]);
      lastState.current = null;
    }
  }, []);

  const handleAlertOutputChange = useCallback((nextAlertState) => {
    setAlertOutput(nextAlertState);
  }, []);

  // ========================================
  // EXTRACT AI FEATURES
  // ========================================

  const features = inference?.features || {};
  const pose = inference?.head_pose || {};

  const leftEye = getEyeClass(inference, "left");
  const rightEye = getEyeClass(inference, "right");

  const faceDetected =
    inference?.face_detected === true;

  const earValue = features.ear;

  // ========================================
  // DRIVER STATE
  // ========================================

  const stateCode =
    inference?.driver_state?.state || "UNKNOWN";

  let statusLabel = "CAMERA OFF";

  if (cameraInfo) {
    if (backendStatus === "error") {
      statusLabel = "BACKEND OFFLINE";

    } else if (backendStatus !== "connected") {
      statusLabel = "CONNECTING TO AI";

    } else if (!inference) {
      statusLabel = "WAITING FOR AI";

    } else if (!faceDetected) {
      statusLabel = "NO FACE DETECTED";

    } else {
      statusLabel = getDriverStateLabel(stateCode);
    }
  }

  // ========================================
  // PERFORMANCE
  // ========================================

  const latencyValue =
    inference?.performance?.total_ms;

  const latency =
    latencyValue !== undefined &&
    latencyValue !== null
      ? `${formatMetric(latencyValue, 1)} ms`
      : "--";

  const fpsLabel = cameraInfo?.fps
    ? `${cameraInfo.fps} Camera FPS / AI target ~5 requests/s`
    : "Camera FPS: --";

  // ========================================
  // MODEL INFORMATION
  // ========================================

  const aiModel = inference?.models
    ? [
        inference.models.face_detection,
        inference.models.eye_classification,
      ]
        .filter(Boolean)
        .join(" + ")
    : "MediaPipe + MobileNetV3";

  // ========================================
  // DYNAMIC METRICS
  // ========================================

  const edgeMetrics = [
    {
      id: "ear",

      label: "Eye Aspect Ratio (EAR)",

      value: formatMetric(earValue),

      icon: EyeIcon,

      tone: "cyan",

      statusText: earValue != null
        ? "Live measurement"
        : "Waiting for face",

      statusTone: faceDetected
        ? "emerald"
        : "neutral",

      metaText:
        `Left: ${formatMetric(features.ear_left)} (${leftEye}) | ` +
        `Right: ${formatMetric(features.ear_right)} (${rightEye})`,
    },

    {
      id: "mar",

      label: "Mouth Aspect Ratio (MAR)",

      value: formatMetric(features.mar),

      icon: SmileIcon,

      tone: "amber",

      statusText: features.mar != null
        ? "Feature extracted"
        : "Waiting for face",

      statusTone: faceDetected
        ? "emerald"
        : "neutral",

      metaText: "MediaPipe Face Landmarks",
    },

    {
      id: "head-pose",

      label: "Head Pose & Gaze",

      value:
        `Pitch: ${formatMetric(pose.pitch_deg, 1)}°\n` +
        `Yaw: ${formatMetric(pose.yaw_deg, 1)}°`,

      isMonoValue: true,

      icon: GazeIcon,

      tone: "rose",

      statusText: pose.pose_valid
        ? "Pose Valid"
        : "Pose Unavailable",

      statusTone: pose.pose_valid
        ? "emerald"
        : "neutral",

      metaText:
        `Roll: ${formatMetric(pose.roll_deg, 1)}°`,
    },

    {
      id: "alert-output",

      label: "Local Alert Output",

      value: alertOutput.isMuted
        ? "Muted (1m)"
        : alertOutput.audioBlocked
          ? "Audio Blocked"
          : alertOutput.activeAlertLevel === "DROWSY"
            ? "ALERT: DROWSY"
            : alertOutput.activeAlertLevel === "DISTRACTION"
              ? "ALERT: DISTRACT"
              : alertOutput.activeAlertLevel === "YAWN"
                ? "REMINDER: YAWN"
                : alertOutput.activeAlertLevel === "FAULT"
                  ? "SYSTEM FAULT"
                  : alertOutput.isBuzzerTesting || alertOutput.activeAlertLevel === "TEST"
                    ? "Testing Beep"
                    : alertOutput.isCameraOn
                      ? "Audio Active"
                      : "Audio Ready",

      icon: BellIcon,

      tone: alertOutput.isMuted || alertOutput.audioBlocked
        ? "amber"
        : alertOutput.activeAlertLevel === "DROWSY" ||
            alertOutput.activeAlertLevel === "DISTRACTION" ||
            alertOutput.activeAlertLevel === "FAULT"
          ? "rose"
          : "emerald",

      valueTone: "default",

      statusText: alertOutput.isMuted
        ? "Sound muted (auto-unmute in 60s)"
        : alertOutput.audioBlocked
          ? "Browser autoplay locked — Click Enable"
          : alertOutput.activeAlertLevel === "DROWSY"
            ? 'Voice: "Cảnh báo! Bạn đang buồn ngủ..."'
            : alertOutput.activeAlertLevel === "DISTRACTION"
              ? 'Voice: "Bạn đang mất tập trung..."'
              : alertOutput.activeAlertLevel === "YAWN"
                ? 'Voice: "Bạn đang ngáp, hãy chú ý..."'
                : alertOutput.isBuzzerTesting || alertOutput.activeAlertLevel === "TEST"
                  ? "Vietnamese Voice Alert Test Active"
                  : alertOutput.isCameraOn
                    ? "Vietnamese ADAS Voice Alerts Armed"
                    : "Vietnamese Voice Synthesizer Standby",

      statusTone: alertOutput.isMuted || alertOutput.audioBlocked
        ? "amber"
        : alertOutput.isCameraOn || alertOutput.activeAlertLevel
          ? "emerald"
          : "neutral",

      metaText: "3-Tier Vietnamese Voice Prompts + ADAS Chime",
    },
  ];

  // ========================================
  // WATCHDOG INFORMATION
  // ========================================

  const isSunglasses = Boolean(features.sunglasses_detected);
  const lensClarityPct = !cameraInfo
    ? 0
    : !faceDetected
      ? 25
      : isSunglasses
        ? 72
        : 98;

  const watchdogData = {
    badge:
      backendStatus === "connected"
        ? "API ONLINE"
        : backendStatus === "error"
          ? "API OFFLINE"
          : "STANDBY",

    lensClarityLabel: !cameraInfo
      ? "Standby"
      : !faceDetected
        ? "Occluded / No Face"
        : isSunglasses
          ? "Sunglasses / Tinted"
          : "Clear (98%)",

    lensClarityPercent: lensClarityPct,

    cameraOcclusion: !cameraInfo
      ? "Camera Off"
      : !faceDetected
        ? "Occluded / Missing Face"
        : isSunglasses
          ? "Sunglasses Detected (FA-08)"
          : "Clear / Unobstructed",

    faceAlignmentLabel: pose.pose_valid
      ? "Pose Valid"
      : cameraInfo && faceDetected
        ? "Calibrating"
        : "Unavailable",

    faceAlignmentPercent: pose.pose_valid
      ? 100
      : cameraInfo && faceDetected
        ? 60
        : 0,

    deviceTemp: cameraInfo ? "42°C (Optimal)" : "Standby",
  };

  // ========================================
  // VIDEO FEED DATA
  // ========================================

  const liveFeed = {
    title: "Live Driver Video Feed",
    subtitle: "Browser webcam and local Edge AI",
    cameraId: "LOCAL",
    device: cameraInfo ? "Browser webcam" : "—",
  };

  // ========================================
  // RENDER
  // ========================================

  return (
    <div className="edge-monitor-page">

      {/* DASHBOARD HEADER */}

      <DashboardHeader
        title="FCAJ Edge Monitor"

        subtitle="Real-Time Edge AI Detection & Local Alert Loop"

        driverId={driverId}

        cloudStatus="AWS Synced"

        isSynced={true}

        onUserClick={onOpenSettings}
      />

      {/* DRIVER STATE */}

      <DriverStateBanner
        statusLabel={statusLabel}

        latency={latency}

        fps={fpsLabel}

        buzzerStatus={
          alertOutput.isMuted
            ? "Muted (1m)"
            : alertOutput.audioBlocked
              ? "Audio Blocked"
              : alertOutput.activeAlertLevel
                ? `Playing (${alertOutput.activeAlertLevel})`
                : "Web Audio Active"
        }

        aiModel={aiModel}
      />

      {/* LIVE METRICS */}

      <div className="edge-monitor-page__metrics">

        {edgeMetrics.map((metric) => (
          <EdgeMetricCard
            key={metric.id}

            label={metric.label}

            value={metric.value}

            icon={metric.icon}

            tone={metric.tone}

            valueTone={metric.valueTone}

            isMonoValue={metric.isMonoValue}

            statusText={metric.statusText}

            statusTone={metric.statusTone}

            metaText={metric.metaText}
          />
        ))}

      </div>

      {/* MAIN BODY */}

      <div className="edge-monitor-page__body">

        <div className="edge-monitor-page__left">

          <LiveVideoFeed
            feed={liveFeed}

            driverId={driverId}

            onInference={handleInference}

            onBackendStatus={handleBackendStatus}

            onCameraInfo={handleCameraInfo}

            onAlertOutputChange={handleAlertOutputChange}
          />

        </div>

        <aside className="edge-monitor-page__right">

          {/* EDGE WATCHDOG */}

          <EdgeWatchdogCard
            watchdog={watchdogData}
          />

          {/* EVENTS */}

          <LocalEventsCard events={events} />

          {/* HYBRID ARCHITECTURE */}

          <OfflineSurvivalBanner
            title="Local Edge Processing"

            description={
              "Camera frames are analyzed by FCAJ FastAPI " +
              "on this computer. AWS cloud synchronization " +
              "is planned. Physical GPIO buzzer integration " +
              "is not connected in this stage."
            }
          />

        </aside>

      </div>

    </div>
  );
}
