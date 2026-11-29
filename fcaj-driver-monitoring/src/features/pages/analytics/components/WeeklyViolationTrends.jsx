import React from "react";
import "./WeeklyViolationTrends.css";

export default function WeeklyViolationTrends({
  data = [],
  activeMetric = "all",
}) {
  const maxTick = Math.max(4, Math.ceil(Math.max(0, ...data.flatMap((item) =>
    [item.drowsiness, item.distraction, item.occlusion])) / 4) * 4);
  const ticks = [maxTick, maxTick * 0.75, maxTick * 0.5, maxTick * 0.25, 0];

  const showDistraction =
    activeMetric === "all" || activeMetric === "distraction";
  const showDrowsiness =
    activeMetric === "all" || activeMetric === "drowsiness";
  const showOcclusion = activeMetric === "all" || activeMetric === "occlusion";

  return (
    <section className="violation-trends-card">
      <div className="violation-trends-card__header">
        <div>
          <h3 className="violation-trends-card__title">
            Daily Recorded Events
          </h3>
          <p className="violation-trends-card__subtitle">
            Counts from the latest AWS response, grouped by day (UTC).
          </p>
        </div>

        <div className="violation-trends-card__legend">
          {showDistraction && (
            <span className="violation-trends-card__legend-item">
              <span className="legend-sq legend-sq--cyan" />
              Distraction
            </span>
          )}
          {showDrowsiness && (
            <span className="violation-trends-card__legend-item">
              <span className="legend-sq legend-sq--amber" />
              Drowsiness
            </span>
          )}
          {showOcclusion && (
            <span className="violation-trends-card__legend-item">
              <span className="legend-sq legend-sq--emerald" />
              Camera Occlusion
            </span>
          )}
        </div>
      </div>

      <div className="violation-trends-chart">
        {/* Y-Axis */}
        <div className="violation-trends-chart__yaxis" aria-hidden="true">
          {ticks.map((tick) => (
            <span key={tick} className="violation-trends-chart__ytick">
              {tick}
            </span>
          ))}
        </div>

        {/* Plot Area */}
        <div className="violation-trends-chart__plot-wrap">
          {/* Grid Lines */}
          <div className="violation-trends-chart__grid" aria-hidden="true">
            {ticks.map((tick) => (
              <div key={tick} className="violation-trends-chart__gridline" />
            ))}
          </div>

          {/* Bars */}
          <div className="violation-trends-chart__bars-row">
            {data.map((item) => {
              const distractionPct = Math.min(
                100,
                Math.round((item.distraction / maxTick) * 100)
              );
              const drowsinessPct = Math.min(
                100,
                Math.round((item.drowsiness / maxTick) * 100)
              );
              const occlusionPct = Math.min(
                100,
                Math.round((item.occlusion / maxTick) * 100)
              );

              return (
                <div
                  key={item.day}
                  className={`violation-trends-chart__group ${
                    item.isPeak ? "violation-trends-chart__group--peak" : ""
                  }`}
                >
                  <div className="violation-trends-chart__bars">
                    {showDistraction && (
                      <div
                        className="trend-bar trend-bar--cyan"
                        style={{ height: `${distractionPct}%` }}
                        title={`${item.day} - Distraction: ${item.distraction}`}
                      />
                    )}
                    {showDrowsiness && (
                      <div
                        className="trend-bar trend-bar--amber"
                        style={{ height: `${drowsinessPct}%` }}
                        title={`${item.day} - Drowsiness: ${item.drowsiness}`}
                      />
                    )}
                    {showOcclusion && (
                      <div
                        className="trend-bar trend-bar--emerald"
                        style={{ height: `${occlusionPct}%` }}
                        title={`${item.day} - Occlusion: ${item.occlusion}`}
                      />
                    )}
                  </div>
                  <span
                    className={`violation-trends-chart__xlabel ${
                      item.isPeak
                        ? "violation-trends-chart__xlabel--peak"
                        : ""
                    }`}
                  >
                    {item.day}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
