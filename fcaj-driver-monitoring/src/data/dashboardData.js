import {
  BarChartIcon,
  MoonIcon,
  AlertTriangleIcon,
  EyeOffIcon,
} from "../shared/components/icons/Icons";

export const DRIVER_TELEMETRY = {
  driverId: "DRV-01",
  cloudStatus: "AWS Synced",
  isSynced: true,
};

export const KPI_STATS = [
  {
    id: "total-events",
    label: "Total Events",
    value: 48,
    icon: BarChartIcon,
    tone: "neutral",
  },
  {
    id: "drowsiness",
    label: "Drowsiness",
    value: 18,
    icon: MoonIcon,
    tone: "amber",
  },
  {
    id: "distraction",
    label: "Distraction",
    value: 20,
    icon: AlertTriangleIcon,
    tone: "rose",
  },
  {
    id: "camera-occluded",
    label: "Camera Occluded",
    value: 10,
    icon: EyeOffIcon,
    tone: "emerald",
  },
];

export const WEEKLY_STATS = [
  { day: "M", distraction: 4, drowsiness: 7 },
  { day: "T", distraction: 8, drowsiness: 10 },
  { day: "W", distraction: 6, drowsiness: 4 },
  { day: "T", distraction: 13, drowsiness: 15 },
  { day: "F", distraction: 8, drowsiness: 9 },
  { day: "S", distraction: 6, drowsiness: 7 },
  { day: "S", distraction: 10, drowsiness: 12 },
];

export const RECENT_EVENTS = [
  {
    id: 1,
    time: "09:25",
    type: "Drowsiness",
    severity: "High",
    cloudStatus: "Synced",
  },
  {
    id: 2,
    time: "09:14",
    type: "Camera Occluded",
    severity: "Medium",
    cloudStatus: "Synced",
  },
  {
    id: 3,
    time: "08:52",
    type: "Distraction",
    severity: "Medium",
    cloudStatus: "Synced",
  },
  {
    id: 4,
    time: "08:30",
    type: "Drowsiness",
    severity: "High",
    cloudStatus: "Synced",
  },
];
