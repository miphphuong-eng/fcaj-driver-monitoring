import React from "react";
import "./AnalyticsStatCard.css";

export default function AnalyticsStatCard({
  label,
  value,
  unit = "",
  subtitle = "",
  hasSparkline = false,
  icon: Icon,
  tone = "cyan",
  valueTone = "neutral",
}) {
  return (
    <article className="analytics-stat-card">
      <div className="analytics-stat-card__top">
        <span className="analytics-stat-card__label">{label}</span>
        {Icon && (
          <span
            className={`analytics-stat-card__icon analytics-stat-card__icon--${tone}`}
          >
            <Icon size={18} />
          </span>
        )}
      </div>

      <div className="analytics-stat-card__body">
        <div className="analytics-stat-card__value-row">
          <span
            className={`analytics-stat-card__value analytics-stat-card__value--${valueTone}`}
          >
            {value}
          </span>
          {unit && <span className="analytics-stat-card__unit">{unit}</span>}
        </div>

        {hasSparkline && (
          <svg
            className="analytics-stat-card__sparkline"
            viewBox="0 0 110 34"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M4 28 C 22 28, 34 19, 52 17 C 66 15, 72 28, 86 24 C 95 21, 95 6, 102 6 C 106 6, 107 14, 108 18"
              stroke="#22d3ee"
              strokeWidth="2.4"
              strokeLinecap="round"
            />
          </svg>
        )}
      </div>

      {subtitle && (
        <p className="analytics-stat-card__subtitle">{subtitle}</p>
      )}
    </article>
  );
}
