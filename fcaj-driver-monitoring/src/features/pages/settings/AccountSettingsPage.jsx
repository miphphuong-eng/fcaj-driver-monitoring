import React, { useState, useEffect } from "react";
import DashboardHeader from "../dashboard/components/DashboardHeader";
import DriverProfileCard from "./components/DriverProfileCard";
import ChangePasswordCard from "./components/ChangePasswordCard";
import { INITIAL_DRIVER_PROFILE } from "../../../data/settingsData";
import { getDriverProfile } from "../../../services/authApi";
import "./AccountSettingsPage.css";

export default function AccountSettingsPage({ onOpenSettings, currentUser, onUpdateCurrentUser }) {
  const currentUsername = currentUser?.username || "drv_annguyen";

  const [profile, setProfile] = useState(() => ({
    fullName: currentUser?.fullName || INITIAL_DRIVER_PROFILE.fullName,
    avatarUrl: currentUser?.avatarUrl || INITIAL_DRIVER_PROFILE.avatarUrl,
    clientLabel: currentUser?.clientLabel || INITIAL_DRIVER_PROFILE.clientLabel,
    username: currentUsername,
    email: currentUser?.email || "",
  }));

  useEffect(() => {
    getDriverProfile(currentUsername)
      .then((data) => {
        if (data && data.fullName) {
          const updated = {
            fullName: data.fullName,
            avatarUrl: data.avatarUrl || "",
            clientLabel: data.clientLabel || "Laptop Edge Client",
            username: data.username || currentUsername,
            email: data.email || "",
          };
          setProfile(updated);
          onUpdateCurrentUser?.(updated);
        }
      })
      .catch(() => {});
  }, [currentUsername]);

  const handleProfileSaved = (newProfile) => {
    setProfile(newProfile);
    onUpdateCurrentUser?.({ ...currentUser, ...newProfile });
  };

  return (
    <div className="settings-page">
      <DashboardHeader
        title="Account Settings"
        subtitle={`Managing driver account: ${currentUsername}`}
        showBell
        hasDivider
        driverId={currentUsername}
        cloudStatus="Profile Synchronized"
        isSynced={true}
        onUserClick={onOpenSettings}
      />

      <div className="settings-page__grid">
        <DriverProfileCard
          profile={profile}
          username={currentUsername}
          onSaveProfile={handleProfileSaved}
        />
        <ChangePasswordCard username={currentUsername} />
      </div>
    </div>
  );
}
