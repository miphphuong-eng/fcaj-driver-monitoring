import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


def project_path(variable: str, default: str) -> Path:
    path = Path(os.environ.get(variable) or default).expanduser()
    return (PROJECT_ROOT / path).resolve()


def cors_origins() -> list[str]:
    raw = os.environ.get("FCAJ_CORS_ORIGINS")
    return [origin.strip() for origin in raw.split(",") if origin.strip()] if raw else list(DEFAULT_ORIGINS)
