import React from "react";
import "./ViolationDonutCard.css";

const RADIUS = 54;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export default function ViolationDonutCard({ totalEvents = 0, items = [] }) {
  const segments = items.reduce((acc, item) => {
    const prevCumulative =
      acc.length > 0 ? acc[acc.length - 1].cumulative : 0;
    const dashLength = (item.percent / 100) * CIRCUMFERENCE;
    const dashOffset = -(prevCumulative / 100) * CIRCUMFERENCE;

    acc.push({
      ...item,
      cumulative: prevCumulative + item.percent,
      dashLength,
      dashOffset,
    });
    return acc;
  }, []);

  return (
    <section className="violation-donut-card">
      <h3 className="violation-donut-card__title">Violation by Type</h3>

      <div className="violation-donut-card__chart">
        <svg
          width="156"
          height="156"
          viewBox="0 0 140 140"
          className="violation-donut-svg"
        >
          <circle
            cx="70"
            cy="70"
            r={RADIUS}
            fill="none"
            stroke="#1b263b"
            strokeWidth="15"
          />

          <g transform="rotate(-90 70 70)">
            {segments.map((seg) => (
              <circle
                key={seg.id}
                cx="70"
                cy="70"
                r={RADIUS}
                fill="none"
                stroke={seg.color}
                strokeWidth="15"
                strokeDasharray={`${seg.dashLength} ${CIRCUMFERENCE}`}
                strokeDashoffset={seg.dashOffset}
                strokeLinecap="butt"
              >
                <title>{`${seg.label}: ${seg.percent.toFixed(1)}%`}</title>
              </circle>
            ))}
          </g>
        </svg>

        <div className="violation-donut-card__center">
          <span className="violation-donut-card__total">{totalEvents}</span>
          <span className="violation-donut-card__events-label">EVENTS</span>
        </div>
      </div>

      <ul className="violation-donut-card__list">
        {items.map((item) => (
          <li key={item.id} className="violation-donut-card__row">
            <span className="violation-donut-card__name">
              <span
                className="violation-donut-card__dot"
                style={{ backgroundColor: item.color }}
              />
              <span>{item.label}</span>
            </span>
            <span className="violation-donut-card__percent">
              {item.percent.toFixed(1)}%
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
