import React from "react";
import {
  AlertTriangleIcon,
  BanIcon,
  UserIcon,
  EyeIcon,
  SunLowIcon,
  CloudIcon,
} from "../../../../shared/components/icons/Icons";
import "./EventAuditTable.css";

function renderViolationIcon(violationType, category) {
  if (violationType.includes("Low Light")) {
    return <SunLowIcon size={15} className="audit-table__icon--cyan" />;
  }
  if (violationType.includes("Gaze")) {
    return <EyeIcon size={15} className="audit-table__icon--sky" />;
  }
  if (violationType.includes("Microsleep")) {
    return <AlertTriangleIcon size={15} className="audit-table__icon--rose" />;
  }
  if (category === "drowsiness") {
    return <AlertTriangleIcon size={15} className="audit-table__icon--amber" />;
  }
  if (category === "occluded") {
    return <BanIcon size={15} className="audit-table__icon--slate" />;
  }
  return <UserIcon size={15} className="audit-table__icon--sky" />;
}

export default function EventAuditTable({
  events = [],
  totalCount = 0,
  currentPage = 1,
  pageSize = 8,
  onPageChange,
}) {
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSize));
  const startIndex = totalCount === 0 ? 0 : (currentPage - 1) * pageSize + 1;
  const endIndex = Math.min(currentPage * pageSize, totalCount);

  const pageNumbers = Array.from({ length: totalPages }, (_, i) => i + 1);

  return (
    <section className="audit-table-card">
      {/* Top Bar */}
      <div className="audit-table-card__header">
        <h3 className="audit-table-card__title">
          RECENT DETECTION EVENTS &amp; AUDIT LOG
        </h3>

        <span className="audit-table-card__stream">
          <span className="audit-table-card__stream-dot" />
          <span>STREAM ACTIVE: 30 FPS</span>
        </span>
      </div>

      {/* Table */}
      <div className="audit-table-card__wrapper">
        <table className="audit-table">
          <thead>
            <tr>
              <th>TIME</th>
              <th>EVENT ID</th>
              <th>DRIVER</th>
              <th>VIOLATION TYPE</th>
              <th>SEVERITY</th>
              <th>EDGE INTERVENTION</th>
              <th>CLOUD STATUS</th>
            </tr>
          </thead>

          <tbody>
            {events.length === 0 ? (
              <tr>
                <td colSpan={7} className="audit-table__empty">
                  No events match the current filter.
                </td>
              </tr>
            ) : (
              events.map((event) => {
                const severityClass = event.severity.toLowerCase();

                return (
                  <tr key={event.key ?? event.id}>
                    <td className="audit-table__time">{event.time}</td>
                    <td className="audit-table__id">{event.id}</td>
                    <td>{event.driverId}</td>
                    <td>
                      <span className="audit-table__violation">
                        {renderViolationIcon(event.violationType, event.category)}
                        <span>{event.violationType}</span>
                      </span>
                    </td>
                    <td>
                      <span
                        className={`audit-table__badge audit-table__badge--${severityClass}`}
                      >
                        {event.severity}
                      </span>
                    </td>
                    <td className="audit-table__intervention">
                      {event.edgeIntervention}
                    </td>
                    <td>
                      <span className="audit-table__cloud">
                        <CloudIcon size={14} />
                        <span>{event.cloudLatency === "—" ? "Received" : "Received (" + event.cloudLatency + ")"}</span>
                      </span>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      <div className="audit-table-card__footer">
        <span className="audit-table-card__summary">
          Showing <strong>{startIndex}</strong> to <strong>{endIndex}</strong> of{" "}
          <strong>{totalCount}</strong> events
        </span>

        <div className="audit-table-card__pagination">
          <button
            type="button"
            disabled={currentPage <= 1}
            onClick={() => onPageChange(currentPage - 1)}
            className="audit-page-btn"
          >
            Prev
          </button>

          {pageNumbers.map((page) => (
            <button
              key={page}
              type="button"
              onClick={() => onPageChange(page)}
              className={`audit-page-btn audit-page-btn--num ${
                page === currentPage ? "audit-page-btn--active" : ""
              }`}
            >
              {page}
            </button>
          ))}

          <button
            type="button"
            disabled={currentPage >= totalPages}
            onClick={() => onPageChange(currentPage + 1)}
            className="audit-page-btn"
          >
            Next
          </button>
        </div>
      </div>
    </section>
  );
}
