import React from "react";
import { TrendingUpIcon } from "../../../../shared/components/icons/Icons";
import "./EventStatCard.css";

export default function EventStatCard({
  label,
  value,
  pillText,
  showTrendIcon = false,
  icon: Icon,
  tone = "cyan",
  valueTone = "neutral",
}) {
  return (
    <article className="event-stat-card">
      <div className="event-stat-card__top">
        <span className="event-stat-card__label">{label}</span>
        <div className={`event-stat-card__icon-box event-stat-card__icon-box--${tone}`}>
          {Icon && <Icon size={19} />}
        </div>
      </div>

      <div className="event-stat-card__bottom">
        <span className={`event-stat-card__value event-stat-card__value--${valueTone}`}>
          {value}
        </span>

        {pillText && (
          <span className={`event-stat-card__pill event-stat-card__pill--${tone}`}>
            {showTrendIcon && <TrendingUpIcon size={12} />}
            <span>{pillText}</span>
          </span>
        )}
      </div>
    </article>
  );
}
