import React from "react";
import "./DriverStateBanner.css";

export default function DriverStateBanner({
  statusLabel,
  latency,
  fps,
  buzzerStatus,
  aiModel,
}) {
  return (
    <section className="driver-state-banner" aria-label="Driver State">
      <div className="driver-state-banner__top">
        <span className="driver-state-banner__caption">DRIVER STATE:</span>
        <span className="driver-state-banner__badge">
          <span className="driver-state-banner__dot" />
          <span>{statusLabel}</span>
        </span>
      </div>

      <div className="driver-state-banner__meta">
        <span className="driver-state-banner__meta-item">
          Inference Latency:{" "}
          <strong className="driver-state-banner__latency">{latency}</strong>{" "}
          <span>({fps})</span>
        </span>

        <span className="driver-state-banner__divider" aria-hidden="true">
          |
        </span>

        <span className="driver-state-banner__meta-item">
          Local Buzzer:{" "}
          <span className="driver-state-banner__buzzer">
            <span className="driver-state-banner__dot" />
            <span>{buzzerStatus}</span>
          </span>
        </span>

        <span className="driver-state-banner__divider" aria-hidden="true">
          |
        </span>

        <span className="driver-state-banner__meta-item">
          AI Model:{" "}
          <code className="driver-state-banner__model">{aiModel}</code>
        </span>
      </div>
    </section>
  );
}
