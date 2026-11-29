import React from "react";
import "./AnalyticsFilterBar.css";

export default function AnalyticsFilterBar({
  tabs = [],
  activeTab,
  onTabChange,
  timeRange,
  onTimeRangeChange,
}) {
  return (
    <div className="analytics-filter-bar">
      <div className="analytics-filter-bar__tabs" role="tablist">
        {tabs.map((tab) => {
          const isActive = tab.key === activeTab;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => onTabChange(tab.key)}
              className={`analytics-tab-btn ${
                isActive ? "analytics-tab-btn--active" : ""
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <div className="analytics-range-toggle" role="group" aria-label="Time Range">
        <button
          type="button"
          onClick={() => onTimeRangeChange("7d")}
          className={`analytics-range-btn ${
            timeRange === "7d" ? "analytics-range-btn--active" : ""
          }`}
        >
          7 DAYS
        </button>
        <span className="analytics-range-divider" aria-hidden="true">
          |
        </span>
        <button
          type="button"
          onClick={() => onTimeRangeChange("30d")}
          className={`analytics-range-btn ${
            timeRange === "30d" ? "analytics-range-btn--active" : ""
          }`}
        >
          30 DAYS
        </button>
      </div>
    </div>
  );
}
