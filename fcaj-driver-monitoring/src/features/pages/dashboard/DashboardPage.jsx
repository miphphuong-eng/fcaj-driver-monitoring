import DashboardHeader from "./components/DashboardHeader";
import StatCard from "./components/StatCard";
import WeeklyDetectionChart from "./components/WeeklyDetectionChart";
import RecentEventsTable from "./components/RecentEventsTable";
import { useDriverEvents } from "../../../hooks/useDriverEvents";
import { useEdgeStatus } from "../../../hooks/useEdgeStatus";
import { DEFAULT_DRIVER_ID } from "../../../services/eventsApi";
import { dailyEventCounts, eventCounts, normalizeEvent } from "../../../services/eventMetrics";
import { BarChartIcon, MoonIcon, AlertTriangleIcon, EyeOffIcon } from "../../../shared/components/icons/Icons";
import "./DashboardPage.css";

export default function DashboardPage({ onOpenSettings, currentUser }) {
  const driverId = currentUser?.driverId || currentUser?.username || DEFAULT_DRIVER_ID;
  const cloud = useDriverEvents(driverId);
  const edge = useEdgeStatus();
  const events = cloud.events.map(normalizeEvent).sort((a, b) => (b.timeMs ?? 0) - (a.timeMs ?? 0));
  const counts = eventCounts(events);
  const session = edge.system?.services?.feature_logger;
  const driver = edge.system?.services?.driver_state;
  const stats = [
    ["Total Events", counts.all, BarChartIcon, "neutral"],
    ["Drowsiness", counts.drowsiness, MoonIcon, "amber"],
    ["Distraction", counts.distraction, AlertTriangleIcon, "rose"],
    ["Camera Occluded", counts.occluded, EyeOffIcon, "neutral"],
  ];
  const recent = events.slice(0, 8).map((event) => ({ ...event, type: event.violationType, cloudStatus: "Received" }));
  const local = [
    ["Backend", edge.loading ? "Checking…" : edge.health?.status === "ok" ? "Online" : "Unavailable"],
    ["MediaPipe", edge.system?.models?.mediapipe ?? "—"],
    ["MobileNet", edge.system?.models?.mobilenet ?? "—"],
    ["Device", edge.system?.gpu ?? edge.system?.device ?? "—"],
    ["Camera", "Off on this page"],
    ["Last driver state", driver?.state ?? "—"],
    ["CSV session", session?.active ? "Recording (" + session.frames_logged + " frames)" : "Inactive"],
  ];
  const hasCloudData = cloud.configured && !cloud.loading && (events.length > 0 || !cloud.error);

  return (
    <div className="dashboard-page">
      <DashboardHeader driverId={driverId} cloudStatus={cloud.status} isSynced={hasCloudData}
        onUserClick={onOpenSettings} />
      <section className="weekly-chart" aria-label="Edge system status">
        <h3 className="weekly-chart__title">Edge System</h3>
        <dl className="edge-system-status">
          {local.map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}
        </dl>
      </section>
      <div className="dashboard-page__stats">
        {stats.map(([label, value, icon, tone]) => (
          <StatCard key={label} label={label} value={hasCloudData ? value : "—"} icon={icon} tone={tone} />
        ))}
      </div>
      {hasCloudData && <WeeklyDetectionChart data={dailyEventCounts(events, 7)} />}
      <RecentEventsTable events={recent} emptyMessage={hasCloudData ? "No events returned." : cloud.status} />
    </div>
  );
}
