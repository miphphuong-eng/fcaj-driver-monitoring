import React from "react";
import "./EdgeMetricCard.css";

export default function EdgeMetricCard({
  label,
  value,
  icon: Icon,
  tone = "cyan",
  valueTone = "default",
  isMonoValue = false,
  statusText,
  statusTone = "emerald",
  metaText,
}) {
  return (
    <article className="edge-metric-card">
      <div className="edge-metric-card__top">
        <div className="edge-metric-card__heading">
          <p className="edge-metric-card__label">{label}</p>
          <p
            className={`edge-metric-card__value edge-metric-card__value--${valueTone} ${
              isMonoValue ? "edge-metric-card__value--mono" : ""
            }`}
          >
            {value}
          </p>
        </div>

        <div
          className={`edge-metric-card__icon-box edge-metric-card__icon-box--${tone}`}
        >
          {Icon && <Icon size={19} />}
        </div>
      </div>

      <div className="edge-metric-card__footer">
        <span
          className={`edge-metric-card__status edge-metric-card__status--${statusTone}`}
        >
          {statusText}
        </span>
        <span className="edge-metric-card__meta">{metaText}</span>
      </div>
    </article>
  );
}
