import "./HourlyRiskChart.css";

export default function HourlyRiskChart({ counts }) {
  const max = Math.max(1, ...counts);
  const points = counts.map((count, hour) => (hour / 23) * 1000 + "," + (145 - (count / max) * 130)).join(" ");
  return (
    <section className="hourly-risk-card">
      <div className="hourly-risk-card__header">
        <h3 className="hourly-risk-card__title">Recorded events by hour (UTC)</h3>
      </div>
      <div className="hourly-risk-chart">
        <svg className="hourly-risk-chart__svg" viewBox="0 0 1000 155" preserveAspectRatio="none" role="img"
          aria-label={counts.map((count, hour) => hour + ":00 " + count).join(", ")}>
          <line x1="0" x2="1000" y1="145" y2="145" stroke="#1e2a40" />
          <polyline points={points} fill="none" stroke="#22d3ee" strokeWidth="2.4" />
        </svg>
        <div className="hourly-risk-chart__xaxis">
          {[0, 4, 8, 12, 16, 20, 23].map((hour) => (
            <span key={hour} className="hourly-risk-chart__xlabel">{String(hour).padStart(2, "0")}:00</span>
          ))}
        </div>
      </div>
    </section>
  );
}
