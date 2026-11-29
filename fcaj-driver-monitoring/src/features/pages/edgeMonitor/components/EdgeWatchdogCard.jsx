import React from "react";
import { ShieldCheckIcon } from "../../../../shared/components/icons/Icons";
import "./EdgeWatchdogCard.css";

export default function EdgeWatchdogCard({ watchdog }) {
  return (
    <section className="watchdog-card">
      <div className="watchdog-card__header">
        <div className="watchdog-card__title-wrap">
          <ShieldCheckIcon size={18} className="watchdog-card__icon" />
          <h3 className="watchdog-card__title">Edge Watchdog &amp; Health</h3>
        </div>

        <span className="watchdog-card__badge">{watchdog.badge}</span>
      </div>

      <div className="watchdog-card__rows">
        <div className="watchdog-card__metric">
          <div className="watchdog-card__row">
            <span className="watchdog-card__label">
              Lens Clarity (Laplacian Var):
            </span>
            <span className="watchdog-card__value watchdog-card__value--emerald">
              {watchdog.lensClarityLabel}
            </span>
          </div>
          <div className="watchdog-card__progress-track">
            <div
              className="watchdog-card__progress-fill watchdog-card__progress-fill--emerald"
              style={{ width: `${watchdog.lensClarityPercent}%` }}
            />
          </div>
        </div>

        <div className="watchdog-card__row">
          <span className="watchdog-card__label">Camera Occlusion:</span>
          <span className="watchdog-card__pill-emerald">
            {watchdog.cameraOcclusion}
          </span>
        </div>

        <div className="watchdog-card__metric">
          <div className="watchdog-card__row">
            <span className="watchdog-card__label">Face Alignment Lock:</span>
            <span className="watchdog-card__value watchdog-card__value--cyan">
              {watchdog.faceAlignmentLabel}
            </span>
          </div>
          <div className="watchdog-card__progress-track">
            <div
              className="watchdog-card__progress-fill watchdog-card__progress-fill--cyan"
              style={{ width: `${watchdog.faceAlignmentPercent}%` }}
            />
          </div>
        </div>

        <div className="watchdog-card__row">
          <span className="watchdog-card__label">Edge Device Temp:</span>
          <span className="watchdog-card__value">{watchdog.deviceTemp}</span>
        </div>
      </div>
    </section>
  );
}
