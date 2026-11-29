const DAY_MS = 86400000;

export function normalizeEvent(event, index) {
  const type = String(event.eventType ?? event.event_type ?? event.type ?? event.violationType ?? "Alert");
  const lower = type.toLowerCase();
  const category = lower.includes("drow") ? "drowsiness"
    : lower.includes("distract") ? "distraction"
      : lower.includes("occlud") ? "occluded" : "other";
  const timestamp = event.timestamp ?? event.time ?? event.created_at;
  const numeric = timestamp != null && /^\d+(\.\d+)?$/.test(String(timestamp)) ? Number(timestamp) : null;
  const parsed = numeric === null ? Date.parse(timestamp) : numeric * (numeric < 1e12 ? 1000 : 1);
  const timeMs = Number.isFinite(parsed) && Math.abs(parsed) <= 8.64e15 ? parsed : null;
  const id = String(event.eventId ?? event.event_id ?? event.id ?? "—");
  return {
    key: id + "-" + index,
    id, category, timeMs,
    time: timeMs === null ? "—" : new Date(timeMs).toLocaleString(),
    driverId: String(event.driverId ?? event.driver_id ?? "—"),
    violationType: { drowsiness: "Drowsiness", distraction: "Distraction", occluded: "Camera Occluded" }[category] ?? type,
    severity: String(event.severity ?? "—"),
    edgeIntervention: String(event.edgeIntervention ?? event.edge_intervention ?? "—"),
    cloudLatency: String(event.cloudLatency ?? event.cloud_latency ?? "—"),
  };
}

export function eventsInRange(events, range, now = Date.now()) {
  if (range === "all") return events;
  const days = range === "24h" ? 1 : Number.parseInt(range, 10);
  return events.filter(({ timeMs }) => timeMs !== null && timeMs >= now - days * DAY_MS && timeMs <= now);
}

export function eventCounts(events) {
  const counts = { drowsiness: 0, distraction: 0, occluded: 0, other: 0, all: events.length };
  for (const event of events) counts[event.category]++;
  return counts;
}

export function dailyEventCounts(events, days, now = Date.now()) {
  const today = Math.floor(now / DAY_MS) * DAY_MS;
  const first = today - (days - 1) * DAY_MS;
  const bins = Array.from({ length: days }, (_, i) => ({
    day: new Date(first + i * DAY_MS).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }),
    distraction: 0, drowsiness: 0, occlusion: 0,
  }));
  for (const event of events) {
    if (event.timeMs === null || event.timeMs > now) continue;
    const bin = bins[Math.floor((event.timeMs - first) / DAY_MS)];
    const key = event.category === "occluded" ? "occlusion" : event.category;
    if (bin && key in bin) bin[key]++;
  }
  return bins;
}

export function hourlyEventCounts(events) {
  const counts = Array(24).fill(0);
  for (const { timeMs } of events) {
    if (timeMs !== null) counts[new Date(timeMs).getUTCHours()]++;
  }
  return counts;
}

export function csvCell(value) {
  const text = String(value ?? "");
  const safe = /^\s*[=+\-@]/.test(text) ? "'" + text : text;
  return '"' + safe.replaceAll('"', '""') + '"';
}
