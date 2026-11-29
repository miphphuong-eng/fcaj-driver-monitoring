import React, { useEffect } from "react";
import { LogoutIcon } from "../icons/Icons";
import "./LogoutConfirmModal.css";

export default function LogoutConfirmModal({
  isOpen,
  onCancel,
  onConfirm,
}) {
  useEffect(() => {
    if (!isOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onCancel?.();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onCancel]);

  if (!isOpen) return null;

  return (
    <div
      className="logout-modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="logout-modal-title"
      onClick={onCancel}
    >
      <div
        className="logout-modal"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="logout-modal__icon-wrap" aria-hidden="true">
          <LogoutIcon size={22} />
        </div>

        <h3 id="logout-modal-title" className="logout-modal__title">
          Confirm Sign Out
        </h3>
        <p className="logout-modal__message">
          Are you sure you want to sign out of{" "}
          <strong>FCAJ Driver Monitoring Systems</strong> and return to the sign-in screen?
        </p>

        <div className="logout-modal__actions">
          <button
            type="button"
            onClick={onCancel}
            className="logout-modal__btn logout-modal__btn--cancel"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="logout-modal__btn logout-modal__btn--confirm"
          >
            Sign Out
          </button>
        </div>
      </div>
    </div>
  );
}
