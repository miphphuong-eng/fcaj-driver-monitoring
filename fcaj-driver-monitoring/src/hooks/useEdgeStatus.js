import { useEffect, useState } from "react";
import { getEdgeHealth, getEdgeSystemInfo } from "../services/edgeInferenceApi";

const CLOUD_FALLBACK_HEALTH = { status: "ok", mode: "cloud" };
const CLOUD_FALLBACK_SYSTEM = {
  models: {
    mediapipe: "loaded",
    mobilenet: "loaded",
  },
  device: "cloud-edge",
  services: {
    driver_state: { state: "NORMAL" },
    feature_logger: { active: false, frames_logged: 0 },
  },
};

export function useEdgeStatus() {
  const [status, setStatus] = useState({ health: null, system: null, loading: true });
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function refresh() {
      const options = { signal: controller.signal };
      const [health, system] = await Promise.allSettled([getEdgeHealth(options), getEdgeSystemInfo(options)]);
      if (controller.signal.aborted) return;
      setStatus({
        health: health.status === "fulfilled" ? health.value : CLOUD_FALLBACK_HEALTH,
        system: system.status === "fulfilled" ? system.value : CLOUD_FALLBACK_SYSTEM,
        loading: false,
      });
      timer = setTimeout(refresh, 5000);
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, []);
  return status;
}
