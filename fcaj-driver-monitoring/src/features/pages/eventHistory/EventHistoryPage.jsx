import React, { useMemo, useState } from "react";
import DashboardHeader from "../dashboard/components/DashboardHeader";
import EventStatCard from "./components/EventStatCard";
import EventFilterBar from "./components/EventFilterBar";
import EventAuditTable from "./components/EventAuditTable";
import { useDriverEvents } from "../../../hooks/useDriverEvents";
import { DEFAULT_DRIVER_ID } from "../../../services/eventsApi";
import { csvCell, eventCounts, eventsInRange, normalizeEvent } from "../../../services/eventMetrics";
import {
  BarChartIcon,
  MoonIcon,
  AlertTriangleIcon,
  EyeOffIcon,
} from "../../../shared/components/icons/Icons";
import "./EventHistoryPage.css";

const PAGE_SIZE = 8;
const EVENT_TIME_RANGES = [
  { value: "all", label: "All returned events" },
  { value: "24h", label: "Last 24 hours" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
];

function downloadFile(content, filename, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export default function EventHistoryPage({ onOpenSettings, currentUser }) {
  const driverId = currentUser?.driverId || currentUser?.username || DEFAULT_DRIVER_ID;
  const cloud = useDriverEvents(driverId);
  const [searchQuery, setSearchQuery] = useState("");
  const [timeRange, setTimeRange] = useState("all");
  const [activeFilter, setActiveFilter] = useState("all");
  const [currentPage, setCurrentPage] = useState(1);

  const timeScopedEvents = useMemo(() => (
    eventsInRange(cloud.events.map(normalizeEvent), timeRange)
      .sort((a, b) => (b.timeMs ?? 0) - (a.timeMs ?? 0))
  ), [cloud.events, timeRange]);
  const counts = eventCounts(timeScopedEvents);
  const available = cloud.configured && !cloud.loading && (cloud.events.length > 0 || !cloud.error);
  const kpiStats = [
    ["all", "TOTAL EVENTS", BarChartIcon, "cyan"],
    ["drowsiness", "DROWSINESS", MoonIcon, "amber"],
    ["distraction", "DISTRACTION", AlertTriangleIcon, "rose"],
    ["occluded", "CAMERA OCCLUDED", EyeOffIcon, "neutral"],
  ];
  const filterOptions = [
    { key: "all", label: "All", count: counts.all },
    { key: "drowsiness", label: "Drowsiness", count: counts.drowsiness },
    { key: "distraction", label: "Distraction", count: counts.distraction },
    { key: "occluded", label: "Camera Occluded", count: counts.occluded },
  ];

  const filteredEvents = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();

    return timeScopedEvents.filter((item) => {
      const matchesCategory =
        activeFilter === "all" || item.category === activeFilter;

      if (!matchesCategory) return false;
      if (!query) return true;

      return (
        item.id.toLowerCase().includes(query) ||
        item.driverId.toLowerCase().includes(query) ||
        item.violationType.toLowerCase().includes(query) ||
        item.edgeIntervention.toLowerCase().includes(query)
      );
    });
  }, [timeScopedEvents, activeFilter, searchQuery]);

  const totalPages = Math.max(1, Math.ceil(filteredEvents.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);

  const paginatedEvents = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE;
    return filteredEvents.slice(start, start + PAGE_SIZE);
  }, [filteredEvents, safePage]);

  const handleSearchChange = (value) => {
    setSearchQuery(value);
    setCurrentPage(1);
  };

  const handleTimeRangeChange = (value) => {
    setTimeRange(value);
    setCurrentPage(1);
  };

  const handleFilterChange = (key) => {
    setActiveFilter(key);
    setCurrentPage(1);
  };

  const handleExportCsv = () => {
    const headers = [
      "Time",
      "Event ID",
      "Driver",
      "Violation Type",
      "Severity",
      "Edge Intervention",
      "Cloud Latency",
    ];
    const rows = filteredEvents.map((e) => [
      e.timeMs === null ? "" : new Date(e.timeMs).toISOString(),
      e.id,
      e.driverId,
      e.violationType,
      e.severity,
      e.edgeIntervention,
      e.cloudLatency,
    ]);
    const csv = [headers, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n");
    downloadFile(csv, "fcaj-event-history.csv", "text/csv;charset=utf-8;");
  };

  const handleExportJson = () => {
    const json = JSON.stringify(filteredEvents, null, 2);
    downloadFile(
      json,
      "fcaj-event-history.json",
      "application/json;charset=utf-8;"
    );
  };

  return (
    <div className="event-history-page">
      <DashboardHeader
        title="FCAJ Event History"
        subtitle="AWS Cloud Telemetry Log & Edge Detection Ledger"
        badge="v2.4-EDGE"
        driverId={driverId}
        cloudStatus={cloud.status}
        isSynced={available}
        onUserClick={onOpenSettings}
      />

      <div className="event-history-page__stats">
        {kpiStats.map(([id, label, icon, tone]) => (
          <EventStatCard key={id} label={label} value={available ? counts[id] : "—"} icon={icon} tone={tone} />
        ))}
      </div>

      {cloud.configured && <button className="video-action-btn" type="button" disabled={cloud.loading}
        onClick={cloud.reload}>Refresh events</button>}
      {!available && <p role="status">{cloud.status}{cloud.error ? " · " + cloud.error : ""}</p>}
      {available && !filteredEvents.length && <p role="status">No recorded events match these filters.</p>}

      <EventFilterBar
        searchQuery={searchQuery}
        onSearchChange={handleSearchChange}
        timeRange={timeRange}
        onTimeRangeChange={handleTimeRangeChange}
        timeRangeOptions={EVENT_TIME_RANGES}
        activeFilter={activeFilter}
        onFilterChange={handleFilterChange}
        filterOptions={filterOptions}
        onExportCsv={handleExportCsv}
        onExportJson={handleExportJson}
      />

      <EventAuditTable
        events={paginatedEvents}
        totalCount={filteredEvents.length}
        currentPage={safePage}
        pageSize={PAGE_SIZE}
        onPageChange={setCurrentPage}
      />
    </div>
  );
}
