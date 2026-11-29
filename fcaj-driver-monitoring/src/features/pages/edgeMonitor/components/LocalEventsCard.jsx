
import React from "react";

import {
  ClockIcon,
} from "../../../../shared/components/icons/Icons";

import "./LocalEventsCard.css";

export default function LocalEventsCard({
  events = [],
  loading = false,
  error = null,
}) {
  return (
    <section className="local-events-card">

      <div className="local-events-card__header">

        <div className="local-events-card__title-wrap">

          <ClockIcon
            size={17}
            className="local-events-card__icon"
          />

          <h3 className="local-events-card__title">
            Local Candidate States
          </h3>

        </div>

        <span className="local-events-card__refresh">
          {loading ? "Loading..." : "Event Monitor"}
        </span>

      </div>

      <div className="local-events-card__list">

        {loading && (
          <p className="local-event-item__detail">
            Loading events...
          </p>
        )}

        {!loading && error && (
          <p className="local-event-item__detail">
            {error}
          </p>
        )}

        {!loading &&
          !error &&
          events.length === 0 && (
            <p className="local-event-item__detail">
              No candidate transitions observed in this camera session.
            </p>
          )}

        {!loading &&
          !error &&
          events.map((event) => (
            <div
              key={event.id}
              className={`local-event-item local-event-item--${
                event.tone || "cyan"
              }`}
            >

              <span
                className={`local-event-item__dot local-event-item__dot--${
                  event.tone || "cyan"
                }`}
              />

              <div className="local-event-item__body">

                <p className="local-event-item__title">
                  {event.title}
                </p>

                <p
                  className={`local-event-item__detail local-event-item__detail--${
                    event.tone || "cyan"
                  }`}
                >
                  {event.detail}
                </p>

              </div>

              <span className="local-event-item__time">
                {event.time}
              </span>

            </div>
          ))}

      </div>

    </section>
  );
}
