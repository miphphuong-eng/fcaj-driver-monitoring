import { registerDriver } from "../../../services/authApi";
import React, { useState } from "react";
import {
  UserIcon,
  LockIcon,
  ShieldIcon,
  EyeIcon,
  EyeOffIcon,
  ArrowRightIcon,
  FileTextIcon,
} from "../../../shared/components/icons/Icons";
import "./AuthForm.css";

export default function RegisterForm({ onRegisterSuccess }) {
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [agreed, setAgreed] = useState(true);

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");

  const handleSubmit = (event) => {
    event.preventDefault();
    const trimmedUser = username.trim();
    const trimmedEmail = email.trim();

    if (!trimmedUser) {
      setErrorMessage("Please enter driver username.");
      return;
    }

    if (!trimmedEmail) {
      setErrorMessage("Please enter email address for account recovery.");
      return;
    }

    if (!trimmedEmail.includes("@") || !trimmedEmail.includes(".")) {
      setErrorMessage("Please enter a valid email address (e.g. example@gmail.com).");
      return;
    }

    if (password.length < 6) {
      setErrorMessage("Password must be at least 6 characters.");
      return;
    }

    if (password !== confirmPassword) {
      setErrorMessage("Passwords do not match.");
      return;
    }

    if (!agreed) {
      setErrorMessage("Please agree to FCAJ Driver Safety Protocol.");
      return;
    }

    setErrorMessage("");
    registerDriver({
      username: trimmedUser,
      fullName: trimmedUser,
      email: trimmedEmail,
      password: password,
    })
      .then(() => {
        onRegisterSuccess?.({ username: trimmedUser });
      })
      .catch((err) => {
        setErrorMessage(err.message || "Registration failed.");
      });
  };

  return (
    <form className="auth-form" onSubmit={handleSubmit}>
      {errorMessage && (
        <p className="auth-feedback auth-feedback--error" role="status">
          {errorMessage}
        </p>
      )}

      {/* Username */}
      <div className="auth-field">
        <div className="auth-field__label-row">
          <label htmlFor="register-username" className="auth-field__label">
            DRIVER USERNAME <span className="auth-field__required">*</span>
          </label>
          <span className="auth-field__hint">UNIQUE DRIVER ID</span>
        </div>

        <div className="auth-input-wrap">
          <UserIcon size={15} className="auth-input-wrap__icon" />
          <input
            id="register-username"
            type="text"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Enter driver username"
            className="auth-input-wrap__input"
          />
        </div>
      </div>

      {/* Email Address */}
      <div className="auth-field">
        <div className="auth-field__label-row">
          <label htmlFor="register-email" className="auth-field__label">
            EMAIL ADDRESS <span className="auth-field__required">*</span>
          </label>
          <span className="auth-field__hint">COGNITO RECOVERY</span>
        </div>

        <div className="auth-input-wrap">
          <FileTextIcon size={15} className="auth-input-wrap__icon" />
          <input
            id="register-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="example@gmail.com"
            className="auth-input-wrap__input"
          />
        </div>
      </div>

      {/* Password */}
      <div className="auth-field">
        <div className="auth-field__label-row">
          <label htmlFor="register-password" className="auth-field__label">
            PASSWORD <span className="auth-field__required">*</span>
          </label>
          <span className="auth-field__hint">SHA-256 ENCRYPTED</span>
        </div>

        <div className="auth-input-wrap">
          <LockIcon size={15} className="auth-input-wrap__icon" />
          <input
            id="register-password"
            type={showPassword ? "text" : "password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Create secure password"
            className="auth-input-wrap__input"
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

      {/* Confirm Password */}
      <div className="auth-field">
        <div className="auth-field__label-row">
          <label htmlFor="register-confirm" className="auth-field__label">
            CONFIRM PASSWORD <span className="auth-field__required">*</span>
          </label>
          <span className="auth-field__hint">CONFIRM MATCH</span>
        </div>

        <div className="auth-input-wrap">
          <ShieldIcon size={15} className="auth-input-wrap__icon" />
          <input
            id="register-confirm"
            type={showConfirm ? "text" : "password"}
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            placeholder="Re-enter password to confirm"
            className="auth-input-wrap__input"
          />
          <button
            type="button"
            onClick={() => setShowConfirm((prev) => !prev)}
            className="auth-eye-btn"
            aria-label={showConfirm ? "Hide password" : "Show password"}
          >
            {showConfirm ? <EyeOffIcon size={15} /> : <EyeIcon size={15} />}
          </button>
        </div>
      </div>

      {/* Agreement */}
      <label className="auth-checkbox">
        <input
          type="checkbox"
          checked={agreed}
          onChange={(e) => setAgreed(e.target.checked)}
        />
        <span>I agree to the FCAJ Driver Safety & Monitoring Protocol</span>
      </label>

      <button type="submit" className="auth-submit-btn">
        <span>REGISTER DRIVER ACCOUNT</span>
        <ArrowRightIcon size={16} />
      </button>

      {/* Bottom Encryption Meta */}
      <div className="auth-form__meta">
        <span className="auth-form__cipher">
          <span className="auth-form__cipher-dot" />
          <span>AES-256 Cipher</span>
        </span>
        <span>AWS COGNITO SECURED</span>
      </div>
    </form>
  );
}
