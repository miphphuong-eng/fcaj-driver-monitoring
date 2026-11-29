import React from "react";
import { UserIcon, BellIcon } from "../../../../shared/components/icons/Icons";
import "./DashboardHeader.css";

export default function DashboardHeader({
  title = "FCAJ Driver Safety Monitoring Dashboard",
  subtitle = "Edge AI & AWS Cloud Telemetry",
  badge = "",
  showBell = false,
  hasDivider = false,
  driverId = "DRV-01",
  cloudStatus = "AWS Synced",
  isSynced = true,
  onUserClick,
}) {
  return (
    <header
      className={`dashboard-header ${
        hasDivider ? "dashboard-header--divided" : ""
      }`}
    >
      <div className="dashboard-header__titles">
        <div className="dashboard-header__title-row">
          <h2 className="dashboard-header__title">{title}</h2>
          {badge && (
            <span className="dashboard-header__version-badge">
              <span className="dashboard-header__version-dot" />
              <span>{badge}</span>
            </span>
          )}
        </div>
        <p className="dashboard-header__subtitle">{subtitle}</p>
      </div>

      <div className="dashboard-header__right">
        <div className="dashboard-header__pill">
          <span className="dashboard-header__driver">
            Driver: <strong>{driverId}</strong>
          </span>

          <span className="dashboard-header__divider" aria-hidden="true">
            |
          </span>

          <span className="dashboard-header__cloud">
            <span>{cloudStatus}</span>
            <span
              className={`dashboard-header__status-dot ${
                isSynced
                  ? "dashboard-header__status-dot--synced"
                  : "dashboard-header__status-dot--pending"
              }`}
            />
          </span>

          {!showBell && (
            <button
              type="button"
              onClick={onUserClick}
              className="dashboard-header__avatar"
              title="Account Settings"
              aria-label="Go to Account Settings"
            >
              <UserIcon size={15} />
            </button>
          )}
        </div>

        {showBell && (
          <>
            <button
              type="button"
              className="dashboard-header__bell-btn"
              aria-label="Notifications"
            >
              <BellIcon size={16} />
            </button>
            <button
              type="button"
              onClick={onUserClick}
              className="dashboard-header__avatar dashboard-header__avatar--lg"
              title="Account Settings"
              aria-label="Go to Account Settings"
            >
              <UserIcon size={16} />
            </button>
          </>
        )}
      </div>
    </header>
  );
}
