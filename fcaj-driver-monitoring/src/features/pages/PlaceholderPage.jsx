import React from "react";

export default function PlaceholderPage({ title, description }) {
  return (
    <div
      style={{
        backgroundColor: "#131c2e",
        border: "1px solid #1e293d",
        borderRadius: "16px",
        padding: "28px",
      }}
    >
      <h2 style={{ margin: 0, fontSize: "22px", color: "#f8fafc" }}>{title}</h2>
      <p style={{ marginTop: "8px", fontSize: "14px", color: "#8b9bb4" }}>
        {description}
      </p>
    </div>
  );
}
