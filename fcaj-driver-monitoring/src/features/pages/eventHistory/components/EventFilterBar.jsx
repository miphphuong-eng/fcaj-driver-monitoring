import React, { useEffect, useRef } from "react";
import {
  SearchIcon,
  CalendarIcon,
  DownloadIcon,
  CodeIcon,
} from "../../../../shared/components/icons/Icons";
import "./EventFilterBar.css";

export default function EventFilterBar({
  searchQuery,
  onSearchChange,
  timeRange,
  onTimeRangeChange,
  timeRangeOptions = [],
  activeFilter,
  onFilterChange,
  filterOptions = [],
  onExportCsv,
  onExportJson,
}) {
  const searchInputRef = useRef(null);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <section className="event-filter-bar" aria-label="Event filters">
      <div className="event-filter-bar__controls">
        {/* Search Input */}
        <div className="event-filter-bar__search">
          <SearchIcon size={16} className="event-filter-bar__search-icon" />
          <input
            ref={searchInputRef}
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search Event ID, Driver or Violation..."
            className="event-filter-bar__input"
            aria-label="Search Event ID, Driver or Violation"
          />
          <kbd className="event-filter-bar__kbd">⌘K</kbd>
        </div>

        {/* Time Range Dropdown */}
        <div className="event-filter-bar__select-wrap">
          <CalendarIcon size={15} className="event-filter-bar__select-icon" />
          <select
            value={timeRange}
            onChange={(e) => onTimeRangeChange(e.target.value)}
            className="event-filter-bar__select"
            aria-label="Select time range"
          >
            {timeRangeOptions.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        {/* Export Actions */}
        <div className="event-filter-bar__exports">
          <button
            type="button"
            onClick={onExportCsv}
            className="event-export-btn event-export-btn--csv"
          >
            <DownloadIcon size={15} />
            <span>Export CSV</span>
          </button>

          <button
            type="button"
            onClick={onExportJson}
            className="event-export-btn event-export-btn--json"
          >
            <CodeIcon size={15} />
            <span>Export JSON</span>
          </button>
        </div>
      </div>

      {/* Category Filter Pills */}
      <div className="event-filter-bar__pills-row">
        <span className="event-filter-bar__label">FILTERS:</span>
        <div className="event-filter-bar__pills">
          {filterOptions.map((item) => {
            const isActive = activeFilter === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => onFilterChange(item.key)}
                className={`event-filter-pill ${
                  isActive ? "event-filter-pill--active" : ""
                }`}
              >
                {item.label} ({item.count})
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
