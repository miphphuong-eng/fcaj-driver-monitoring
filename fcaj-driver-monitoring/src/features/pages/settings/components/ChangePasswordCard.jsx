import { changeDriverPassword } from "../../../../services/authApi";
import React, { useMemo, useState } from "react";
import {
  InfoIcon,
  LockIcon,
  ShieldIcon,
  CheckIcon,
  CheckCircleIcon,
  EyeIcon,
  EyeOffIcon,
  KeyIcon,
} from "../../../../shared/components/icons/Icons";
import "./ChangePasswordCard.css";

function evaluatePassword(password) {
  const hasMinLength = password.length >= 8;
  const hasUpperLowerNumber =
    /[a-z]/.test(password) && /[A-Z]/.test(password) && /\d/.test(password);
  const hasSpecial = /[^a-zA-Z0-9]/.test(password);

  let activeSegments = 0;
  if (password.length > 0) activeSegments = 1;
  if (hasMinLength) activeSegments = 2;
  if (hasMinLength && hasUpperLowerNumber) activeSegments = 3;
  if (hasMinLength && hasUpperLowerNumber && hasSpecial) activeSegments = 4;

  let tone = "slate";
  let strengthLabel = "Too weak";
  if (activeSegments === 1) {
    tone = "rose";
    strengthLabel = "Weak";
  } else if (activeSegments === 2) {
    tone = "amber";
    strengthLabel = "Medium";
  } else if (activeSegments === 3) {
    tone = "cyan";
    strengthLabel = "Strong";
  } else if (activeSegments === 4) {
    tone = "emerald";
    strengthLabel = "Very Strong";
  }

  return {
    hasMinLength,
    hasUpperLowerNumber,
    hasSpecial,
    activeSegments,
    tone,
    strengthLabel,
  };
}

export default function ChangePasswordCard({ username = "drv_annguyen" }) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const [feedback, setFeedback] = useState({ message: "", isError: false });

  const strength = useMemo(() => evaluatePassword(newPassword), [newPassword]);

  const handleSubmit = (event) => {
    event.preventDefault();

    if (!currentPassword) {
      setFeedback({
        message: "Please enter your current password.",
        isError: true,
      });
      return;
    }

    if (newPassword.length < 6) {
      setFeedback({
        message: "New password must be at least 6 characters.",
        isError: true,
      });
      return;
    }

    if (newPassword !== confirmPassword) {
      setFeedback({
        message: "New passwords do not match.",
        isError: true,
      });
      return;
    }

    setFeedback({ message: "Updating password on Backend...", isError: false });
    changeDriverPassword({ currentPassword, newPassword }, username)
      .then((res) => {
        setFeedback({ message: res.message, isError: false });
        setCurrentPassword("");
        setNewPassword("");
        setConfirmPassword("");
      })
      .catch((err) => {
        setFeedback({ message: err.message || "Failed to update password.", isError: true });
      });
  };

  return (
    <section className="password-card">
      <div className="password-card__header">
        <h3 className="password-card__title">Security & Password</h3>
        <p className="password-card__subtitle">
          Ensure your driver account ({username}) uses a strong password
        </p>
      </div>

      <form className="password-card__form" onSubmit={handleSubmit}>
        {/* Current Password */}
        <div className="settings-field">
          <label htmlFor="current-password" className="settings-field__label">
            CURRENT PASSWORD
          </label>
          <div className="settings-input-wrap">
            <LockIcon size={16} className="settings-input-wrap__icon" />
            <input
              id="current-password"
              type={showCurrent ? "text" : "password"}
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Enter current password"
              className="settings-input-wrap__input"
            />
            <button
              type="button"
              onClick={() => setShowCurrent((prev) => !prev)}
              className="password-eye-btn"
              aria-label={showCurrent ? "Hide password" : "Show password"}
            >
              {showCurrent ? <EyeOffIcon size={16} /> : <EyeIcon size={16} />}
            </button>
          </div>
        </div>

        {/* New Password */}
        <div className="settings-field">
          <label htmlFor="new-password" className="settings-field__label">
            NEW PASSWORD
          </label>
          <div className="settings-input-wrap">
            <ShieldIcon size={16} className="settings-input-wrap__icon" />
            <input
              id="new-password"
              type={showNew ? "text" : "password"}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Enter new password"
              className="settings-input-wrap__input"
            />
            <button
              type="button"
              onClick={() => setShowNew((prev) => !prev)}
              className="password-eye-btn"
              aria-label={showNew ? "Hide password" : "Show password"}
            >
              {showNew ? <EyeOffIcon size={16} /> : <EyeIcon size={16} />}
            </button>
          </div>

          <div className="password-strength">
            <div className="password-strength__bars" aria-hidden="true">
              {[1, 2, 3, 4].map((segment) => {
                const isFilled = segment <= strength.activeSegments;
                let segClass = "password-strength__bar";
                if (isFilled) {
                  segClass +=
                    segment === 3 && strength.activeSegments === 3
                      ? " password-strength__bar--amber"
                      : ` password-strength__bar--${strength.tone}`;
                }
                return <span key={segment} className={segClass} />;
              })}
            </div>
            <span
              className={`password-strength__label password-strength__label--${strength.tone}`}
            >
              {strength.strengthLabel}
            </span>
          </div>
        </div>

        {/* Confirm New Password */}
        <div className="settings-field">
          <label htmlFor="confirm-password" className="settings-field__label">
            CONFIRM NEW PASSWORD
          </label>
          <div className="settings-input-wrap">
            <CheckIcon size={16} className="settings-input-wrap__icon" />
            <input
              id="confirm-password"
              type={showConfirm ? "text" : "password"}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Confirm new password"
              className="settings-input-wrap__input"
            />
            <button
              type="button"
              onClick={() => setShowConfirm((prev) => !prev)}
              className="password-eye-btn"
              aria-label={showConfirm ? "Hide password" : "Show password"}
            >
              {showConfirm ? <EyeOffIcon size={16} /> : <EyeIcon size={16} />}
            </button>
          </div>
        </div>

        {/* Password Checklist */}
        <div className="password-rules">
          <div
            className={`password-rule ${
              strength.hasMinLength ? "password-rule--ok" : ""
            }`}
          >
            {strength.hasMinLength ? (
              <CheckCircleIcon size={15} className="password-rule__check" />
            ) : (
              <span className="password-rule__box" />
            )}
            <span>At least 8 characters</span>
          </div>

          <div
            className={`password-rule ${
              strength.hasUpperLowerNumber ? "password-rule--ok" : ""
            }`}
          >
            {strength.hasUpperLowerNumber ? (
              <CheckCircleIcon size={15} className="password-rule__check" />
            ) : (
              <span className="password-rule__box" />
            )}
            <span>Upper/lowercase &amp; numbers</span>
          </div>

          <div
            className={`password-rule ${
              strength.hasSpecial ? "password-rule--ok" : ""
            }`}
          >
            {strength.hasSpecial ? (
              <CheckCircleIcon size={15} className="password-rule__check" />
            ) : (
              <span className="password-rule__box" />
            )}
            <span>Special character (!, @, #)</span>
          </div>
        </div>

        <button type="submit" className="password-card__submit-btn">
          <KeyIcon size={15} />
          <span>UPDATE PASSWORD</span>
        </button>

        {feedback.message && (
          <p
            className={`settings-feedback ${
              feedback.isError
                ? "settings-feedback--error"
                : "settings-feedback--success"
            }`}
            role="status"
          >
            {feedback.message}
          </p>
        )}
      </form>
    </section>
  );
}
