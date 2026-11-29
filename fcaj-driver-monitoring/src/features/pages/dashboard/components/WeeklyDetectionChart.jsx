import React from "react";
import "./WeeklyDetectionChart.css";

export default function WeeklyDetectionChart({ data = [] }) {
  const maxVal = Math.max(
    1,
    ...data.flatMap((item) => [item.distraction, item.drowsiness])
  );

  return (
    <section className="weekly-chart">
      <div className="weekly-chart__header">
        <h3 className="weekly-chart__title">Weekly Detection Statistics</h3>

        <div className="weekly-chart__legend">
          <span className="weekly-chart__legend-item">
            <span className="weekly-chart__legend-dot weekly-chart__legend-dot--cyan" />
            Distraction
          </span>
          <span className="weekly-chart__legend-item">
            <span className="weekly-chart__legend-dot weekly-chart__legend-dot--amber" />
            Drowsiness
          </span>
        </div>
      </div>

      <div className="weekly-chart__plot">
        {data.map((item, idx) => {
          const distractionHeight = Math.max(
            0,
            Math.round((item.distraction / maxVal) * 100)
          );
          const drowsinessHeight = Math.max(
            0,
            Math.round((item.drowsiness / maxVal) * 100)
          );

          return (
            <div key={`${item.day}-${idx}`} className="weekly-chart__group">
              <div className="weekly-chart__bars">
                <div
                  className="weekly-chart__bar weekly-chart__bar--cyan"
                  style={{ height: `${distractionHeight}%` }}
                  title={`${item.day} - Distraction: ${item.distraction}`}
                />
                <div
                  className="weekly-chart__bar weekly-chart__bar--amber"
                  style={{ height: `${drowsinessHeight}%` }}
                  title={`${item.day} - Drowsiness: ${item.drowsiness}`}
                />
              </div>
            </div>
          );
        })}
      </div>

      <div className="weekly-chart__labels">
        {data.map((item, idx) => (
          <span key={`${item.day}-label-${idx}`} className="weekly-chart__day">
            {item.day}
          </span>
        ))}
      </div>
    </section>
  );
}
