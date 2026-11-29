import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

const CAR_FAVICON_DATA_URI =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64' fill='none'%3E%3Crect x='2' y='2' width='60' height='60' rx='14' fill='%230a1526' stroke='%2322d3ee' stroke-width='3'/%3E%3Cpath d='M23 13C25.5 10.8 28.6 9.6 32 9.6C35.4 9.6 38.5 10.8 41 13' stroke='%2338bdf8' stroke-width='2.6' stroke-linecap='round'/%3E%3Cpath d='M26.5 17C28.1 15.7 29.9 15 32 15C34.1 15 35.9 15.7 37.5 17' stroke='%2322d3ee' stroke-width='2.6' stroke-linecap='round'/%3E%3Cpath d='M16 32L20.5 22.5C21.6 20.3 23.8 19 26.2 19H37.8C40.2 19 42.4 20.3 43.5 22.5L48 32' stroke='%2322d3ee' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round'/%3E%3Crect x='12' y='31' width='40' height='14' rx='5' fill='%2310233f' stroke='%2322d3ee' stroke-width='3.2'/%3E%3Crect x='16' y='35.5' width='8' height='4.5' rx='2' fill='%23ffffff'/%3E%3Crect x='40' y='35.5' width='8' height='4.5' rx='2' fill='%23ffffff'/%3E%3Crect x='26.5' y='36.5' width='11' height='4' rx='2' fill='%2338bdf8'/%3E%3Crect x='15' y='45' width='8' height='7' rx='2.2' fill='%2322d3ee'/%3E%3Crect x='41' y='45' width='8' height='7' rx='2.2' fill='%2322d3ee'/%3E%3C/svg%3E";

try {
  document.title = "FCAJ Driver Safety Monitoring";
  const existingIcons = document.querySelectorAll("link[rel*='icon']");
  existingIcons.forEach((el) => el.parentNode?.removeChild(el));
  const link = document.createElement("link");
  link.rel = "icon";
  link.type = "image/svg+xml";
  link.href = CAR_FAVICON_DATA_URI;
  document.head.appendChild(link);
} catch {
  // Ignore head mutation issues
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
