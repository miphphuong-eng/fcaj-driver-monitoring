import {
  EyeIcon,
  SmileIcon,
  GazeIcon,
  BellIcon,
} from "../shared/components/icons/Icons";

export const DRIVER_STATE_DATA = {
  statusLabel: "Alert & Focused (Tỉnh táo)",
  latency: "28ms",
  fps: "30 FPS",
  buzzerStatus: "Ready (Active)",
  aiModel: "YOLOv8-Face + ResNet-EAR",
};

export const EDGE_METRICS = [
  {
    id: "ear",
    label: "Eye Aspect Ratio (EAR)",
    value: "0.32",
    icon: EyeIcon,
    tone: "cyan",
    statusText: "Awake / Normal",
    statusTone: "emerald",
    metaText: "Limit: < 0.20",
  },
  {
    id: "mar",
    label: "Mouth Aspect Ratio (MAR)",
    value: "0.18",
    icon: SmileIcon,
    tone: "amber",
    statusText: "No Yawn Detected",
    statusTone: "neutral",
    metaText: "Limit: > 0.60",
  },
  {
    id: "head-pose",
    label: "Head Pose & Gaze",
    value: "Pitch: +2° |\nYaw: -1°",
    isMonoValue: true,
    icon: GazeIcon,
    tone: "rose",
    statusText: "Centered / Road Looking",
    statusTone: "emerald",
    metaText: "Roll: 0.4°",
  },
  {
    id: "buzzer-loop",
    label: "Local Buzzer Alert Loop",
    value: "Armed /\nStandby",
    icon: BellIcon,
    tone: "emerald",
    valueTone: "emerald",
    statusText: "0ms Offline Latency",
    statusTone: "cyan",
    metaText: "GPIO Active",
  },
];

export const VIDEO_FEED_DATA = {
  title: "Live Driver Video Feed",
  subtitle: "Cabin Infrared Camera 01 (Wide-Angle RTSP)",
  cameraId: "CAM_CABIN_01",
  isLive: true,
  resolution: "640x480 @ 30 FPS",
  device: "NVIDIA Jetson Orin Nano",
  localIo: "Active (GPIO PIN 18)",
  driverBadge: "DRIVER: AWAKE",
  timestamp: "09:26:45 UTC+7",
  faceConfidence: "FACE #01 (99.4%)",
  telemetryLine: "PITCH: +2.1°   YAW: -1.4°   CONF: 0.99",
  earNominal: "EAR: 0.32 (NOMINAL)",
  failsafeLabel: "FAILSAFE: LOCAL ACTIVE",
};

export const WATCHDOG_DATA = {
  badge: "All Healthy",
  lensClarityLabel: "Sharp (Score: 242)",
  lensClarityPercent: 86,
  cameraOcclusion: "Clear (No obstruction)",
  faceAlignmentLabel: "100% Tracking",
  faceAlignmentPercent: 100,
  deviceTemp: "42.8°C (Normal)",
};

export const LOCAL_EVENTS = [
  {
    id: 1,
    title: "Drowsiness Warning",
    detail: "Buzzer Beep Triggered (300ms)",
    time: "09:25:14",
    tone: "rose",
  },
  {
    id: 2,
    title: "Face Re-acquisition",
    detail: "Tracking confidence 99.7%",
    time: "09:21:55",
    tone: "cyan",
  },
  {
    id: 3,
    title: "System Loop Health Check",
    detail: "GPIO & Sensor check OK",
    time: "09:18:00",
    tone: "emerald",
  },
];

export const OFFLINE_SURVIVAL_INFO = {
  title: "100% Offline Survival Loop",
  description:
    "The physical buzzer activates locally in under 30ms upon micro-sleep detection, completely independent of vehicle cellular connectivity or AWS cloud availability.",
};
