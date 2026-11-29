import { loginDriver } from "../../../services/authApi";
import React, { useState } from "react";
import {
  UserIcon,
  EyeIcon,
  EyeOffIcon,
  ArrowRightIcon,
} from "../../../shared/components/icons/Icons";
import "./AuthForm.css";

export default function LoginForm({
  onForgotPassword,
  initialUsername = "",
  noticeMessage = "",
  onLoginSuccess,
}) {
  const [username, setUsername] = useState(initialUsername);
  const [password, setPassword] = useState("");
  const [rememberSession, setRememberSession] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [feedback, setFeedback] = useState({ message: "", tone: "" });

  const handleSubmit = (event) => {
    event.preventDefault();
    const trimmedUser = username.trim();

    if (!trimmedUser) {
      setFeedback({
        message: "Please enter your driver username.",
        tone: "error",
      });
      return;
    }

    if (!password.trim()) {
      setFeedback({
        message: "Please enter your password.",
        tone: "error",
      });
      return;
    }

    setFeedback({ message: "Authenticating credentials...", tone: "info" });
    loginDriver(trimmedUser, password, rememberSession)
      .then((res) => {
        setFeedback({ message: "Sign in successful!", tone: "success" });
        onLoginSuccess?.(res.user);
      })
      .catch((err) => {
        setFeedback({ message: err.message || "Invalid username or password.", tone: "error" });
      });
  };

  const activeMessage = feedback.message || noticeMessage;
  const activeTone = feedback.message ? feedback.tone : "success";

  return (
    <form className="auth-form" onSubmit={handleSubmit}>
      {activeMessage && (
        <p className={`auth-feedback auth-feedback--${activeTone}`} role="status">
          {activeMessage}
        </p>
      )}

      {/* Username */}
      <div className="auth-field">
        <div className="auth-field__label-row">
          <label htmlFor="login-username" className="auth-field__label">
            USERNAME <span className="auth-field__required">*</span>
          </label>
          <span className="auth-field__hint">DRIVER ACCOUNT</span>
        </div>

        <div className="auth-input-wrap">
          <UserIcon size={15} className="auth-input-wrap__icon" />
          <input
            id="login-username"
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="drv_annguyen"
            className="auth-input-wrap__input"
          />
        </div>
      </div>

      {/* Password */}
      <div className="auth-field">
        <div className="auth-field__label-row">
          <label htmlFor="login-password" className="auth-field__label">
            PASSWORD <span className="auth-field__required">*</span>
          </label>
          <button
            type="button"
            onClick={onForgotPassword}
            className="auth-field__link-btn"
          >
            Forgot Password?
          </button>
        </div>

        <div className="auth-input-wrap">
          <input
            id="login-password"
            type={showPassword ? "text" : "password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Enter password"
            className="auth-input-wrap__input auth-input-wrap__input--no-left"
          />
          <button
            type="button"
            onClick={() => setShowPassword((prev) => !prev)}
            className="auth-eye-btn"
            aria-label={showPassword ? "Hide password" : "Show password"}
          >
            {showPassword ? <EyeOffIcon size={15} /> : <EyeIcon size={15} />}
          </button>
        </div>
      </div>

      {/* Remember & CAN-bus */}
      <div className="auth-options-row">
        <label className="auth-checkbox">
          <input
            type="checkbox"
            checked={rememberSession}
            onChange={(e) => setRememberSession(e.target.checked)}
          />
          <span>Remember session</span>
        </label>

        <span className="auth-canbus-status">
          <span className="auth-canbus-dot" />
          <span>CAN-bus Linked</span>
        </span>
      </div>

      <button type="submit" className="auth-submit-btn">
        <span>SIGN IN</span>
        <ArrowRightIcon size={16} />
      </button>

      <div className="auth-form__single-dot" aria-hidden="true" />
    </form>
  );
}
