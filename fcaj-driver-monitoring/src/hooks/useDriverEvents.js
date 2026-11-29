import { useEffect, useState } from "react";
import { cloudConfigured, DEFAULT_DRIVER_ID, fetchDriverEvents } from "../services/eventsApi";

export function useDriverEvents(driverId = DEFAULT_DRIVER_ID, limit = 5000) {
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(cloudConfigured);
  const [receivedAt, setReceivedAt] = useState(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!cloudConfigured) return undefined;
    const controller = new AbortController();
    fetchDriverEvents({ driverId, limit, signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        setEvents(result.events);
        setReceivedAt(Date.now());
        setError(null);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setEvents([]);
        setError(err.message);
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [driverId, limit, revision]);

  return {
    events, loading, error, receivedAt, configured: cloudConfigured,
    status: !cloudConfigured ? "AWS not configured" : loading ? "Syncing…" : error ? "AWS unavailable" : "AWS Synced",
    reload() {
      if (!cloudConfigured) return;
      setLoading(true);
      setError(null);
      setRevision((current) => current + 1);
    },
  };
}
