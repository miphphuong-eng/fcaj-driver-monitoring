import React from "react";
import {
  AlertTriangleIcon,
  BanIcon,
  UserIcon,
  CloudIcon,
} from "../../../../shared/components/icons/Icons";
import "./RecentEventsTable.css";

function renderEventIcon(type) {
  switch (type) {
    case "Drowsiness":
      return <AlertTriangleIcon size={15} className="events-table__icon--amber" />;
    case "Camera Occluded":
      return <BanIcon size={15} className="events-table__icon--rose" />;
    case "Distraction":
      return <UserIcon size={15} className="events-table__icon--sky" />;
    default:
      return null;
  }
}

export default function RecentEventsTable({ events = [], emptyMessage = "No events returned." }) {
  return (
    <section className="events-table-card">
      <h3 className="events-table-card__title">Recent Events</h3>

      <div className="events-table-card__wrapper">
        <table className="events-table">
          <thead>
            <tr>
              <th>Time</th>
              <th>Event Type</th>
              <th>Severity</th>
              <th>Cloud Status</th>
            </tr>
          </thead>

          <tbody>
            {!events.length && <tr><td colSpan={4}>{emptyMessage}</td></tr>}
            {events.map((event) => {
              const severityClass = event.severity.toLowerCase();

              return (
                <tr key={event.key ?? event.id}>
                  <td className="events-table__time">{event.time}</td>

                  <td>
                    <span className="events-table__type">
                      {renderEventIcon(event.type)}
                      <span>{event.type}</span>
                    </span>
                  </td>

                  <td>
                    <span
                      className={`events-table__badge events-table__badge--${severityClass}`}
                    >
                      {event.severity}
                    </span>
                  </td>

                  <td>
                    <span className="events-table__cloud">
                      <CloudIcon size={14} />
                      <span>{event.cloudStatus}</span>
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
