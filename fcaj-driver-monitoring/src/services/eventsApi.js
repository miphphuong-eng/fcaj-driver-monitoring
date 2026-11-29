const CLOUD_API_URL =
  import.meta.env?.VITE_API_BASE_URL?.trim() ||
  "https://o0ffwvi2v5.execute-api.ap-southeast-1.amazonaws.com";
const LOCAL_BACKEND_URL = "http://127.0.0.1:8000";
const PERSONAL_EVENTS_STORAGE_KEY = "fcaj_personal_driver_events_v2";

export const DEFAULT_DRIVER_ID =
  import.meta.env?.VITE_DEFAULT_DRIVER_ID || "driver-01";
export const cloudConfigured = true;

function loadAllPersonalEvents() {
  try {
    const raw = localStorage.getItem(PERSONAL_EVENTS_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveAllPersonalEvents(events) {
  try {
    localStorage.setItem(
      PERSONAL_EVENTS_STORAGE_KEY,
      JSON.stringify(events.slice(0, 5000))
    );
  } catch {
    // Ignore storage quota issues
  }
}

export function normalizeCloudRecord(raw, fallbackDriverId = DEFAULT_DRIVER_ID) {
  if (!raw || typeof raw !== "object") return null;

  const ts =
    raw.timestamp ||
    raw.created_at ||
    (raw.timeMs ? new Date(raw.timeMs).toISOString() : new Date().toISOString());
  const parsedMs = Number.isFinite(raw.timeMs)
    ? Number(raw.timeMs)
    : Date.parse(ts);
  const timeMs = Number.isFinite(parsedMs) ? parsedMs : Date.now();
  const dt = new Date(timeMs);

  const rawType = String(
    raw.violationType ?? raw.event_type ?? raw.eventType ?? raw.type ?? "Distraction"
  ).trim();
  const lower = rawType.toLowerCase();
  const category =
    raw.category ||
    (lower.includes("drow") || lower.includes("yawn")
      ? "drowsiness"
      : lower.includes("distract")
        ? "distraction"
        : lower.includes("occlud")
          ? "occluded"
          : "other");

  const violationType =
    rawType === "DROWSINESS"
      ? "Drowsiness"
      : rawType === "DISTRACTION"
        ? "Distraction"
        : rawType;

  const driverId = String(
    raw.driverId ?? raw.driver_id ?? fallbackDriverId
  ).trim();

  const id = String(
    raw.id ?? raw.event_id ?? raw.eventId ?? `#EVT-${Math.floor(10000 + (timeMs % 90000))}`
  );

  return {
    id,
    time:
      raw.time && /^\d{2}:\d{2}:\d{2}/.test(String(raw.time))
        ? raw.time
        : dt.toLocaleTimeString("en-GB", { hour12: false }),
    timestamp: ts,
    timeMs,
    driverId,
    category,
    violationType,
    severity:
      raw.severity || (category === "drowsiness" ? "High" : category === "occluded" ? "Low" : "Medium"),
    edgeIntervention:
      raw.edgeIntervention ?? raw.edge_intervention ?? "Local Audio Alert",
    cloudLatency: raw.cloudLatency ?? raw.cloud_latency ?? "14ms",
    timeframe: "24h",
    synced_to_aws: Boolean(raw.synced_to_aws ?? true),
    metrics: raw.metrics || {
      ear: Number(raw.ear ?? 0),
      mar: Number(raw.mar ?? 0),
    },
  };
}

async function pushEventDirectlyToAws(ev) {
  if (!CLOUD_API_URL || !ev) return false;
  try {
    const resp = await fetch(`${CLOUD_API_URL.replace(/\/+$/, "")}/events`, {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: JSON.stringify({
        event_id: ev.id,
        driver_id: ev.driverId,
        event_type: ev.violationType,
        severity: ev.severity,
        edge_intervention: ev.edgeIntervention,
        ear: ev.metrics?.ear ?? 0.2,
        mar: ev.metrics?.mar ?? 0.3,
        timestamp: ev.timestamp || new Date(ev.timeMs || Date.now()).toISOString(),
      }),
    });
    return resp.ok;
  } catch {
    return false;
  }
}

export async function recordDriverEvent({
  driverId = DEFAULT_DRIVER_ID,
  violationType = "Distraction",
  severity = "Medium",
  edgeIntervention = "Local Audio Alert",
  metrics = {},
} = {}) {
  const nowMs = Date.now();
  const dt = new Date(nowMs);
  const cleanDriver = String(driverId || DEFAULT_DRIVER_ID).trim();
  const lower = String(violationType).toLowerCase();
  const category =
    lower.includes("drow") || lower.includes("yawn")
      ? "drowsiness"
      : lower.includes("distract")
        ? "distraction"
        : "occluded";

  const newEvent = {
    id: `#EVT-${Math.floor(10000 + (nowMs % 90000))}`,
    time: dt.toLocaleTimeString("en-GB", { hour12: false }),
    timestamp: dt.toISOString(),
    timeMs: nowMs,
    driverId: cleanDriver,
    category,
    violationType,
    severity,
    edgeIntervention,
    cloudLatency: `${12 + (nowMs % 14)}ms`,
    timeframe: "24h",
    synced_to_aws: false,
    metrics: metrics || {},
  };

  // 1. Save immediately in browser storage
  const all = loadAllPersonalEvents();
  saveAllPersonalEvents([newEvent, ...all]);

  // 2. Sync to Local FastAPI Backend if running
  fetch(`${LOCAL_BACKEND_URL}/events`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(newEvent),
  }).catch(() => {});

  // 3. Sync directly to AWS API Gateway -> Lambda DriverEventWriter -> DynamoDB DriverMonitoringEvents
  pushEventDirectlyToAws(newEvent).then((ok) => {
    if (ok) {
      const updated = loadAllPersonalEvents().map((item) =>
        item.id === newEvent.id ? { ...item, synced_to_aws: true } : item
      );
      saveAllPersonalEvents(updated);
    }
  });

  return newEvent;
}

// ERR-08: Automatic Offline-to-Online Retry Queue
// Whenever Internet connection is restored (or every 8 seconds), flush any unsynced local events to AWS DynamoDB
export async function flushPendingAwsEvents() {
  if (typeof navigator !== "undefined" && navigator.onLine === false) return 0;
  const all = loadAllPersonalEvents();
  const unsynced = all.filter((e) => e && !e.synced_to_aws);
  if (unsynced.length === 0) return 0;

  let syncedCount = 0;
  for (const ev of unsynced) {
    const ok = await pushEventDirectlyToAws(ev);
    if (ok) {
      ev.synced_to_aws = true;
      syncedCount += 1;
    }
  }
  if (syncedCount > 0) {
    saveAllPersonalEvents(all);
  }
  return syncedCount;
}

if (typeof window !== "undefined") {
  window.addEventListener("online", () => {
    void flushPendingAwsEvents();
  });
  window.setInterval(() => {
    void flushPendingAwsEvents();
  }, 8000);
}

function mergeAndDeduplicateEvents(remoteEvents, driverId, limit) {
  const target = String(driverId || DEFAULT_DRIVER_ID).trim().toLowerCase();

  const localPersonal = loadAllPersonalEvents()
    .map((e) => normalizeCloudRecord(e, driverId))
    .filter(
      (e) => e && String(e.driverId || "").trim().toLowerCase() === target
    );

  // Flush any unsynced local events in the background to AWS DynamoDB
  for (const localEv of localPersonal) {
    if (!localEv.synced_to_aws) {
      pushEventDirectlyToAws(localEv).then((ok) => {
        if (ok) localEv.synced_to_aws = true;
      });
    }
  }

  const normalizedRemote = (Array.isArray(remoteEvents) ? remoteEvents : [])
    .map((e) => normalizeCloudRecord(e, driverId))
    .filter(
      (e) => e && String(e.driverId || "").trim().toLowerCase() === target
    );

  const seenKeys = new Set();
  const merged = [];

  for (const ev of [...normalizedRemote, ...localPersonal]) {
    // Deduplicate by event ID or 2-second timestamp bucket + category
    const tsBucket = Math.floor((ev.timeMs || 0) / 2000);
    const dedupKey = `${tsBucket}-${ev.category}`;
    const idKey = ev.id;

    if (!seenKeys.has(idKey) && !seenKeys.has(dedupKey)) {
      seenKeys.add(idKey);
      seenKeys.add(dedupKey);
      merged.push(ev);
    }
  }

  merged.sort((a, b) => (b.timeMs ?? 0) - (a.timeMs ?? 0));
  return merged.slice(0, limit);
}

async function queryAwsGatewayForDriver(driverId, limit, signal) {
  if (!CLOUD_API_URL) return [];
  const baseUrl = `${CLOUD_API_URL.replace(/\/+$/, "")}/events`;
  const cleanId = String(driverId || DEFAULT_DRIVER_ID).trim();

  // Query exact driver_id
  const candidates = [cleanId];
  if (cleanId.toLowerCase() !== cleanId) {
    candidates.push(cleanId.toLowerCase());
  }

  const results = await Promise.all(
    candidates.map(async (candidate) => {
      try {
        const cloudUrl = new URL(baseUrl);
        cloudUrl.searchParams.set("driver_id", candidate);
        cloudUrl.searchParams.set("limit", String(limit));
        const deadline = AbortSignal.timeout(4500);
        const resp = await fetch(cloudUrl, {
          method: "GET",
          signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
        });
        if (!resp.ok) return [];
        const data = await resp.json();
        return Array.isArray(data?.events) ? data.events : [];
      } catch {
        return [];
      }
    })
  );

  return results.flat();
}

export async function fetchDriverEvents({
  driverId = DEFAULT_DRIVER_ID,
  limit = 5000,
  signal,
} = {}) {
  // Query both Local Edge Backend (if running) and AWS API Gateway in parallel for full sync
  const [localEvents, cloudEvents] = await Promise.all([
    (async () => {
      try {
        const localUrl = new URL(`${LOCAL_BACKEND_URL}/events`);
        localUrl.searchParams.set("driver_id", driverId);
        localUrl.searchParams.set("limit", String(limit));
        const deadline = AbortSignal.timeout(3000);
        const resp = await fetch(localUrl, {
          method: "GET",
          signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
        });
        if (resp.ok) {
          const data = await resp.json();
          return Array.isArray(data?.events) ? data.events : [];
        }
      } catch {
        // Local backend not running (e.g., on CloudFront)
      }
      return [];
    })(),
    queryAwsGatewayForDriver(driverId, limit, signal),
  ]);

  const combinedRemote = [...cloudEvents, ...localEvents];
  const personal = mergeAndDeduplicateEvents(combinedRemote, driverId, limit);

  return {
    driverId,
    count: personal.length,
    events: personal,
  };
}
