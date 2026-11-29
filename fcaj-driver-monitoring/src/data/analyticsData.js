import {
  BarChartIcon,
  MoonIcon,
  AlertTriangleIcon,
  VideoIcon,
} from "../shared/components/icons/Icons";

export const ANALYTICS_KPI_BY_RANGE = {
  "7d": [
    {
      id: "total-incidents",
      label: "TOTAL INCIDENTS",
      value: "48",
      hasSparkline: true,
      icon: BarChartIcon,
      tone: "cyan",
      valueTone: "neutral",
    },
    {
      id: "drowsiness-score",
      label: "DROWSINESS (EAR/PERCLOS)",
      value: "0.14",
      subtitle: "Safe < 0.18",
      icon: MoonIcon,
      tone: "amber",
      valueTone: "amber",
    },
    {
      id: "distraction-rate",
      label: "DISTRACTION RATE",
      value: "2.4",
      unit: "/hr",
      subtitle: "Gaze & Head Pose",
      icon: AlertTriangleIcon,
      tone: "rose",
      valueTone: "rose",
    },
    {
      id: "camera-occluded",
      label: "CAMERA OCCLUDED",
      value: "10",
      subtitle: "Webcam Check",
      icon: VideoIcon,
      tone: "emerald",
      valueTone: "emerald",
    },
  ],
  "30d": [
    {
      id: "total-incidents",
      label: "TOTAL INCIDENTS",
      value: "184",
      hasSparkline: true,
      icon: BarChartIcon,
      tone: "cyan",
      valueTone: "neutral",
    },
    {
      id: "drowsiness-score",
      label: "DROWSINESS (EAR/PERCLOS)",
      value: "0.15",
      subtitle: "Safe < 0.18",
      icon: MoonIcon,
      tone: "amber",
      valueTone: "amber",
    },
    {
      id: "distraction-rate",
      label: "DISTRACTION RATE",
      value: "2.1",
      unit: "/hr",
      subtitle: "Gaze & Head Pose",
      icon: AlertTriangleIcon,
      tone: "rose",
      valueTone: "rose",
    },
    {
      id: "camera-occluded",
      label: "CAMERA OCCLUDED",
      value: "29",
      subtitle: "Webcam Check",
      icon: VideoIcon,
      tone: "emerald",
      valueTone: "emerald",
    },
  ],
};

export const ANALYTICS_TABS = [
  { key: "all", label: "ALL METRICS" },
  { key: "drowsiness", label: "DROWSINESS" },
  { key: "distraction", label: "DISTRACTION" },
  { key: "occlusion", label: "CAMERA OCCLUSION" },
];

export const WEEKLY_TRENDS_BY_RANGE = {
  "7d": [
    { day: "MON", distraction: 4.2, drowsiness: 5.0, occlusion: 1.5 },
    { day: "TUE", distraction: 6.0, drowsiness: 6.8, occlusion: 1.0 },
    { day: "WED", distraction: 5.0, drowsiness: 3.3, occlusion: 2.0 },
    {
      day: "THU",
      distraction: 8.8,
      drowsiness: 10.6,
      occlusion: 2.5,
      isPeak: true,
    },
    { day: "FRI", distraction: 6.8, drowsiness: 6.7, occlusion: 1.2 },
    { day: "SAT", distraction: 4.2, drowsiness: 5.0, occlusion: 0.8 },
    { day: "SUN", distraction: 6.8, drowsiness: 7.8, occlusion: 1.0 },
  ],
  "30d": [
    { day: "MON", distraction: 5.4, drowsiness: 6.2, occlusion: 2.1 },
    { day: "TUE", distraction: 7.1, drowsiness: 7.9, occlusion: 1.6 },
    { day: "WED", distraction: 6.2, drowsiness: 4.8, occlusion: 2.4 },
    {
      day: "THU",
      distraction: 9.8,
      drowsiness: 11.4,
      occlusion: 3.2,
      isPeak: true,
    },
    { day: "FRI", distraction: 7.4, drowsiness: 7.1, occlusion: 1.8 },
    { day: "SAT", distraction: 5.0, drowsiness: 5.8, occlusion: 1.2 },
    { day: "SUN", distraction: 7.6, drowsiness: 8.4, occlusion: 1.5 },
  ],
};

export const VIOLATION_BREAKDOWN_BY_RANGE = {
  "7d": {
    totalEvents: 48,
    items: [
      {
        id: "drowsiness",
        label: "Drowsiness / Microsleep",
        percent: 38,
        color: "#f59e0b",
      },
      {
        id: "gaze",
        label: "Gaze Off-Road",
        percent: 32,
        color: "#00cfd5",
      },
      {
        id: "head-pose",
        label: "Head Pose Pitch/Yaw",
        percent: 18,
        color: "#f43f5e",
      },
      {
        id: "occluded",
        label: "Camera Occluded",
        percent: 12,
        color: "#10b981",
      },
    ],
  },
  "30d": {
    totalEvents: 184,
    items: [
      {
        id: "drowsiness",
        label: "Drowsiness / Microsleep",
        percent: 41,
        color: "#f59e0b",
      },
      {
        id: "gaze",
        label: "Gaze Off-Road",
        percent: 29,
        color: "#00cfd5",
      },
      {
        id: "head-pose",
        label: "Head Pose Pitch/Yaw",
        percent: 14,
        color: "#f43f5e",
      },
      {
        id: "occluded",
        label: "Camera Occluded",
        percent: 16,
        color: "#10b981",
      },
    ],
  },
};

export const HOURLY_RISK_HOURS = [
  "00:00",
  "02:00",
  "04:00",
  "06:00",
  "08:00",
  "10:00",
  "12:00",
  "14:00",
  "18:00",
  "20:00",
  "22:00",
  "24:00",
];
