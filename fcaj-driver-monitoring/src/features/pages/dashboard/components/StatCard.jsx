import React from "react";
import "./StatCard.css";

export default function StatCard({ label, value, icon: Icon, tone = "neutral" }) {
  return (
    <article className="stat-card">
      <div className="stat-card__info">
        <p className="stat-card__label">{label}</p>
        <p className={`stat-card__value stat-card__value--${tone}`}>{value}</p>
      </div>

      <div className={`stat-card__icon-box stat-card__icon-box--${tone}`}>
        {Icon && <Icon size={20} />}
      </div>
    </article>
  );
}
