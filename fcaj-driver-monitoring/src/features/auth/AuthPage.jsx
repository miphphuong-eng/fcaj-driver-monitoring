import React, { useState } from "react";
import {
  BrandLensIcon,
  CloudIcon,
  LoginIcon,
  UserPlusIcon,
} from "../../shared/components/icons/Icons";
import LoginForm from "./components/LoginForm";
import RegisterForm from "./components/RegisterForm";
import ForgotPasswordForm from "./components/ForgotPasswordForm";
import "./AuthPage.css";

export default function AuthPage({
  mode = "login",
  onModeChange,
  onLoginSuccess,
}) {
  const [prefilledUsername, setPrefilledUsername] = useState("");
  const [loginNotice, setLoginNotice] = useState("");

  const handleSwitchMode = (nextMode) => {
    setLoginNotice("");
    onModeChange?.(nextMode);
  };

  const handleRegisterSuccess = ({ username }) => {
    setPrefilledUsername(username);
    setLoginNotice(
      `Account "${username}" registered successfully! Please sign in.`
    );
    onModeChange?.("login");
  };

  return (
    <div className="auth-page">
      <div className="auth-page__backdrop" aria-hidden="true" />

      {/* Top Header */}
      <header className="auth-header">
        <div className="auth-header__brand">
          <div className="auth-header__logo">
            <BrandLensIcon size={20} />
          </div>
          <div>
            <div className="auth-header__title-row">
              <span className="auth-header__title">FCAJ SYSTEMS</span>
              <span className="auth-header__badge">AUTH v2.4</span>
            </div>
            <p className="auth-header__subtitle">
              DRIVER MONITORING &amp; FLEET TELEMETRY
            </p>
          </div>
        </div>

        <div className="auth-header__statuses">
          <span className="auth-status-pill">
            <span className="auth-status-pill__dot" />
            <span>EDGE AI STATUS ACTIVE</span>
          </span>
          <span className="auth-status-pill auth-status-pill--cloud">
            <CloudIcon size={13} />
            <span>AWS CLOUD CONNECTED</span>
          </span>
        </div>
      </header>

      {/* Main Centered Auth Card */}
      <main className="auth-main">
        <div className="auth-card-wrapper">
          <div className="auth-card">
            <span className="auth-corner auth-corner--tl" aria-hidden="true" />
            <span className="auth-corner auth-corner--tr" aria-hidden="true" />
            <span className="auth-corner auth-corner--bl" aria-hidden="true" />
            <span className="auth-corner auth-corner--br" aria-hidden="true" />

            {/* Mode Switcher */}
            <div className="auth-tabs" role="tablist" aria-label="Auth mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "login"}
                onClick={() => handleSwitchMode("login")}
                className={`auth-tab ${
                  mode === "login" ? "auth-tab--active" : ""
                }`}
              >
                <LoginIcon size={15} />
                <span>SIGN IN</span>
              </button>

              <button
                type="button"
                role="tab"
                aria-selected={mode === "register"}
                onClick={() => handleSwitchMode("register")}
                className={`auth-tab ${
                  mode === "register" ? "auth-tab--active" : ""
                }`}
              >
                <UserPlusIcon size={15} />
                <span>REGISTER DRIVER</span>
              </button>
            </div>

            {/* Active Form */}
            {mode === "login" && (
              <LoginForm
                key={prefilledUsername}
                initialUsername={prefilledUsername}
                noticeMessage={loginNotice}
                onLoginSuccess={onLoginSuccess}
                onForgotPassword={() => handleSwitchMode("forgot-password")}
              />
            )}
            {mode === "register" && (
              <RegisterForm onRegisterSuccess={handleRegisterSuccess} />
            )}
            {mode === "forgot-password" && (
              <ForgotPasswordForm
                onCancel={() => handleSwitchMode("login")}
                onSuccess={(msg) => {
                  setLoginNotice(msg);
                  handleSwitchMode("login");
                }}
              />
            )}
          </div>

          {/* Hardware Telemetry Strip */}
          <div className="auth-hardware-bar">
            <span className="auth-hardware-bar__device">FCAJ LOCAL EDGE</span>
            <span className="auth-hardware-bar__desc">
              Webcam Feed available in Edge Monitor
            </span>
          </div>
        </div>
      </main>

      {/* Bottom Telemetry Footer */}
      <footer className="auth-footer">
        <div className="auth-footer__left">
          <span className="auth-footer__network">
            {"// FCAJ TELEMETRY NETWORK"}
          </span>
          <span>LOCAL DEMO ACCESS</span>
        </div>

        <div className="auth-footer__right">
          <span>FLEET SAFETY PROTOCOL</span>
          <span>DISPATCH SUPPORT: 1900-FCAJ</span>
        </div>
      </footer>
    </div>
  );
}
