import React from "react";
import { LogoutIcon, BrandLensIcon } from "../icons/Icons";
import { DEFAULT_NAV_ITEMS } from "./sidebarConfig";
import "./sidebar.css";

export default function Sidebar({
  navItems = DEFAULT_NAV_ITEMS,
  activeTab = "dashboard",
  onSelectTab,
  onLogout,
  brandTitle = "FCAJ",
  brandHighlight = "SYSTEMS",
  brandSubtitle = "DRIVER MONITORING",
  className = "",
}) {
  return (
    <aside className={`sidebar ${className}`.trim()}>
      <div className="sidebar__top">
        <div className="sidebar__brand">
          <div className="sidebar__brand-logo">
            <BrandLensIcon size={22} />
          </div>
          <div>
            <h1 className="sidebar__brand-title">
              <span className="sidebar__brand-accent">{brandTitle}</span>{" "}
              <span className="sidebar__brand-main">{brandHighlight}</span>
            </h1>
            <p className="sidebar__brand-subtitle">{brandSubtitle}</p>
          </div>
        </div>

        <nav className="sidebar__nav" aria-label="Sidebar Navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = item.key === activeTab;

            return (
              <button
                key={item.key}
                type="button"
                onClick={() => onSelectTab?.(item.key, item)}
                className={`sidebar__item ${
                  isActive ? "sidebar__item--active" : ""
                }`}
                aria-current={isActive ? "page" : undefined}
              >
                <span className="sidebar__item-left">
                  {Icon && <Icon className="sidebar__item-icon" size={17} />}
                  <span className="sidebar__item-label">{item.label}</span>
                </span>

                {isActive && <span className="sidebar__active-dot" />}
              </button>
            );
          })}
        </nav>
      </div>

      <div className="sidebar__footer">
        <button
          type="button"
          onClick={onLogout}
          className="sidebar__logout"
        >
          <LogoutIcon className="sidebar__logout-icon" size={17} />
          <span>Sign Out</span>
        </button>
      </div>
    </aside>
  );
}
