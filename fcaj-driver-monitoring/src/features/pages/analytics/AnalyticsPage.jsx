import { useEffect, useState } from "react";
import DashboardHeader from "../dashboard/components/DashboardHeader";
import AnalyticsStatCard from "./components/AnalyticsStatCard";
import AnalyticsFilterBar from "./components/AnalyticsFilterBar";
import WeeklyViolationTrends from "./components/WeeklyViolationTrends";
import ViolationDonutCard from "./components/ViolationDonutCard";
import HourlyRiskChart from "./components/HourlyRiskChart";
import { useDriverEvents } from "../../../hooks/useDriverEvents";
import { DEFAULT_DRIVER_ID } from "../../../services/eventsApi";
import { getFeatureSummary } from "../../../services/edgeInferenceApi";
import { dailyEventCounts, eventCounts, eventsInRange, hourlyEventCounts, normalizeEvent } from "../../../services/eventMetrics";
import { BarChartIcon, MoonIcon, AlertTriangleIcon, EyeOffIcon } from "../../../shared/components/icons/Icons";
import "./AnalyticsPage.css";

const TABS = [
  { key: "all", label: "All metrics" },
  { key: "drowsiness", label: "Drowsiness" },
  { key: "distraction", label: "Distraction" },
  { key: "occlusion", label: "Camera occlusion" },
];

export default function AnalyticsPage({ onOpenSettings, currentUser }) {
  const driverId = currentUser?.driverId || currentUser?.username || DEFAULT_DRIVER_ID;
  const cloud = useDriverEvents(driverId);
  const [range, setRange] = useState("7d");
  const [metric, setMetric] = useState("all");
  const [session, setSession] = useState({ loading: true });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    getFeatureSummary({ signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setSession({ data }); })
      .catch(() => { if (!controller.signal.aborted) setSession({ error: true }); });
    return () => controller.abort();
  }, [revision]);

  const now = cloud.receivedAt ?? Date.now();
  const events = eventsInRange(cloud.events.map(normalizeEvent), range, now);
  const counts = eventCounts(events);
  const dataReady = cloud.configured && !cloud.loading && (cloud.events.length > 0 || !cloud.error);
  const cards = [
    ["all", "Events in range", BarChartIcon, "cyan"],
    ["drowsiness", "Drowsiness", MoonIcon, "amber", "#f59e0b"],
    ["distraction", "Distraction", AlertTriangleIcon, "rose", "#22d3ee"],
    ["occluded", "Camera occlusion", EyeOffIcon, "neutral", "#6ee7b7"],
    ["other", "Other", BarChartIcon, "neutral", "#94a3b8"],
  ];
  const breakdown = cards.slice(1).map(([id, label, , , color]) => ({
    id, label, color, percent: counts.all ? (counts[id] / counts.all) * 100 : 0,
  }));
  const features = session.data?.features;
  return (
    <div className="analytics-page">
      <DashboardHeader title="FCAJ Analytics" subtitle="Cloud events and local feature recordings"
        driverId={driverId} cloudStatus={cloud.status} isSynced={dataReady} onUserClick={onOpenSettings} />
      <AnalyticsFilterBar tabs={TABS} activeTab={metric} onTabChange={setMetric}
        timeRange={range} onTimeRangeChange={setRange} />
      <div className="analytics-page__stats">
        {cards.slice(0, 4).map(([id, label, icon, tone]) => (
          <AnalyticsStatCard key={id} label={label} value={dataReady ? counts[id] : "—"}
            subtitle="From the latest AWS response" icon={icon} tone={tone} />
        ))}
      </div>
      {dataReady && <div className="analytics-page__middle">
        <WeeklyViolationTrends data={dailyEventCounts(events, Number.parseInt(range, 10), now)} activeMetric={metric} />
        <ViolationDonutCard totalEvents={counts.all} items={breakdown} />
      </div>}
      {dataReady && <HourlyRiskChart counts={hourlyEventCounts(events)} />}
      <section className="weekly-chart" aria-label="Local session summary">
        <h3 className="weekly-chart__title">Local CSV Session</h3>
        <button className="video-action-btn" type="button" disabled={session.loading}
          onClick={() => { setSession({ loading: true }); setRevision((previous) => previous + 1); }}>
          Refresh session
        </button>
        {session.loading && <p role="status">Loading session…</p>}
        {session.error && <p role="status">Local session summary unavailable.</p>}
        {session.data && !session.data.session_id && <p>No local CSV session in this process.</p>}
        {session.data?.session_id && <>
          <dl className="edge-system-status">
            <div><dt>Session</dt><dd>{session.data.session_id}</dd></div>
            <div><dt>Frames</dt><dd>{session.data.frames_logged}</dd></div>
            <div><dt>Face frames</dt><dd>{session.data.face_frames}</dd></div>
            <div><dt>Pose frames</dt><dd>{session.data.pose_frames}</dd></div>
            <div><dt>Duration</dt><dd>{(session.data.duration_ms / 1000).toFixed(1)} s</dd></div>
            {Object.entries(features).map(([key, { mean, samples }]) => (
              <div key={key}><dt>{key} mean</dt><dd>{mean ?? "—"} ({samples} samples)</dd></div>
            ))}
            {Object.entries(session.data.driver_state_counts).map(([key, count]) => (
              <div key={key}><dt>{key}</dt><dd>{count} frames</dd></div>
            ))}
          </dl>
        </>}
      </section>
    </div>
  );
}
