import React from "react";
import Sidebar from "../shared/components/sidebar/sidebar";
import "./MainLayout.css";

export default function MainLayout({
  activeTab,
  onSelectTab,
  onLogout,
  children,
}) {
  return (
    <div className="main-layout">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={onSelectTab}
        onLogout={onLogout}
      />

      <main className="main-layout__content">
        <div className="main-layout__container">{children}</div>
      </main>
    </div>
  );
}
