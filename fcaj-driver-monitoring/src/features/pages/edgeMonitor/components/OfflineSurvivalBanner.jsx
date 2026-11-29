import React from "react";
import { ZapIcon } from "../../../../shared/components/icons/Icons";
import "./OfflineSurvivalBanner.css";

export default function OfflineSurvivalBanner({ title, description }) {
  return (
    <section className="offline-banner">
      <div className="offline-banner__icon" aria-hidden="true">
        <ZapIcon size={17} />
      </div>

      <div className="offline-banner__content">
        <h4 className="offline-banner__title">{title}</h4>
        <p className="offline-banner__description">{description}</p>
      </div>
    </section>
  );
}
