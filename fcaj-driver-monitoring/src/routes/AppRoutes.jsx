import React from "react";
import DashboardPage from "../features/pages/dashboard/DashboardPage";
import EdgeMonitorPage from "../features/pages/edgeMonitor/EdgeMonitorPage";
import EventHistoryPage from "../features/pages/eventHistory/EventHistoryPage";
import AnalyticsPage from "../features/pages/analytics/AnalyticsPage";
import AccountSettingsPage from "../features/pages/settings/AccountSettingsPage";

export default function AppRoutes({ activeTab, onNavigate, currentUser, onUpdateCurrentUser }) {
  const handleOpenSettings = () => onNavigate?.("settings");

  switch (activeTab) {
    case "dashboard":
      return <DashboardPage onOpenSettings={handleOpenSettings} currentUser={currentUser} />;
    case "edge-monitor":
      return <EdgeMonitorPage onOpenSettings={handleOpenSettings} currentUser={currentUser} />;
    case "event-history":
      return <EventHistoryPage onOpenSettings={handleOpenSettings} currentUser={currentUser} />;
    case "analytics":
      return <AnalyticsPage onOpenSettings={handleOpenSettings} currentUser={currentUser} />;
    case "settings":
      return (
        <AccountSettingsPage
          onOpenSettings={handleOpenSettings}
          currentUser={currentUser}
          onUpdateCurrentUser={onUpdateCurrentUser}
        />
      );
    default:
      return <DashboardPage onOpenSettings={handleOpenSettings} currentUser={currentUser} />;
  }
}
