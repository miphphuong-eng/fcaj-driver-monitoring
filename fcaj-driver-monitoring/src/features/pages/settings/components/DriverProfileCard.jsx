import { updateDriverProfile } from "../../../../services/authApi";
import React, { useRef, useState, useEffect } from "react";
import {
  UserIcon,
  PencilIcon,
} from "../../../../shared/components/icons/Icons";
import "./DriverProfileCard.css";

export default function DriverProfileCard({ profile, username = "drv_annguyen", onSaveProfile }) {
  const fileInputRef = useRef(null);
  const [fullName, setFullName] = useState(profile?.fullName || "");
  const [avatarUrl, setAvatarUrl] = useState(profile?.avatarUrl || "");
  const [statusMessage, setStatusMessage] = useState("");
  const [isError, setIsError] = useState(false);

  useEffect(() => {
    if (profile?.fullName) {
      setFullName(profile.fullName);
    }
    if (profile?.avatarUrl !== undefined) {
      setAvatarUrl(profile.avatarUrl);
    }
  }, [profile]);

  const handleAvatarChange = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setAvatarUrl(reader.result);
        setIsError(false);
        setStatusMessage("New profile avatar selected. Click Save to synchronize.");
      }
    };
    reader.readAsDataURL(file);
  };

  const handleSubmit = (event) => {
    event.preventDefault();
    const trimmed = fullName.trim();
    if (!trimmed) {
      setIsError(true);
      setStatusMessage("Please enter driver Full Name.");
      return;
    }

    setStatusMessage("Saving driver profile to Backend...");
    updateDriverProfile(
      { fullName: trimmed, avatarUrl, clientLabel: profile?.clientLabel || "Laptop Edge Client" },
      username
    )
      .then((res) => {
        setIsError(false);
        setStatusMessage("Profile updated and synchronized successfully!");
        onSaveProfile?.(res.user);
      })
      .catch((err) => {
        setIsError(true);
        setStatusMessage(err.message || "Profile update failed.");
      });
  };

  return (
    <section className="profile-card">
      <div className="profile-card__header">
        <h3 className="profile-card__title">Driver Profile Information</h3>
        <p className="profile-card__subtitle">
          Update driver display name and account details for: <strong style={{ color: "#38bdf8" }}>{username}</strong>
        </p>
      </div>

      <div className="profile-preview-box">
        <div className="profile-preview-box__avatar-wrap">
          {avatarUrl ? (
            <img
              src={avatarUrl}
              alt={fullName || "Driver avatar"}
              className="profile-preview-box__avatar-img"
            />
          ) : (
            <div className="profile-preview-box__avatar-fallback">
              <UserIcon size={28} />
            </div>
          )}

          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="profile-preview-box__edit-btn"
            title="Change Avatar"
            aria-label="Change avatar"
          >
            <PencilIcon size={11} />
          </button>

          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            onChange={handleAvatarChange}
            className="profile-preview-box__file-input"
          />
        </div>

        <div className="profile-preview-box__info">
          <h4 className="profile-preview-box__name">
            {fullName.trim() || username}
          </h4>
          <p className="profile-preview-box__role">ID: {username} | {profile?.clientLabel || "Laptop Edge Client"}</p>
        </div>
      </div>

      <form className="profile-card__form" onSubmit={handleSubmit}>
        <div className="settings-field">
          <label htmlFor="driver-full-name" className="settings-field__label">
            FULL NAME <span className="settings-field__required">*</span>
          </label>

          <div className="settings-input-wrap">
            <UserIcon size={16} className="settings-input-wrap__icon" />
            <input
              id="driver-full-name"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Enter driver full name"
              className="settings-input-wrap__input"
            />
          </div>

          <p className="settings-field__helper">
            Synchronized with FCAJ Backend & Amazon Cognito user pool.
          </p>
        </div>

        <button type="submit" className="profile-card__save-btn">
          SAVE PROFILE CHANGES
        </button>

        {statusMessage && (
          <p
            className={`settings-feedback ${
              isError ? "settings-feedback--error" : "settings-feedback--success"
            }`}
            role="status"
          >
            {statusMessage}
          </p>
        )}
      </form>
    </section>
  );
}
