"""
Central configuration for OrbitGuard.

Every tunable knob for the pipeline lives here so the rest of the codebase
never hardcodes a magic number.
"""

import os
from pathlib import Path

# --- Paths -------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
SAMPLE_TLE_FILE = DATA_DIR / "sample_tles.txt"
SNAPSHOT_TLE_FILE = DATA_DIR / "snapshot_tles.txt"
SNAPSHOT_DATE = "2026-12-27"
HISTORY_DB_PATH = Path(
    os.environ.get("ORBITGUARD_DB_PATH", str(DATA_DIR / "orbitguard_history.db"))
)

CACHE_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

# --- CelesTrak -----------------------------------------------------------
# CelesTrak publishes TLE sets grouped by category. "stations" is a small,
# fast group (ISS, Tiangong, etc.) that is good for local testing.
# Full catalogs like "active" or "starlink" are much larger.
CELESTRAK_URL_TEMPLATE = (
    "https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=tle"
)
DEFAULT_GROUP = os.environ.get("ORBITGUARD_GROUP", "stations")

# How long a cached TLE file is considered fresh before re-fetching.
CACHE_TTL_SECONDS = int(os.environ.get("ORBITGUARD_CACHE_TTL", 60 * 60 * 3))  # 3h
TELEMETRY_REFRESH_SECONDS = int(os.environ.get("ORBITGUARD_TELEMETRY_REFRESH_SECONDS", 60 * 15))  # 15m
TELEMETRY_CONNECT_TIMEOUT = float(os.environ.get("ORBITGUARD_TELEMETRY_CONNECT_TIMEOUT", 5.0))
TELEMETRY_READ_TIMEOUT = float(os.environ.get("ORBITGUARD_TELEMETRY_READ_TIMEOUT", 15.0))
TELEMETRY_COOLDOWN_SECONDS = int(os.environ.get("ORBITGUARD_TELEMETRY_COOLDOWN_SECONDS", 300))  # 5m on 403/429

# TLEs older than this at assessment time are flagged as stale.
STALE_TLE_THRESHOLD_HOURS = float(os.environ.get("ORBITGUARD_STALE_TLE_HOURS", 48.0))

# Reference combined hard-body radius (meters) used ONLY when explicitly
# computing parametric / user-supplied covariance Pc without a custom HBR.
DEFAULT_HARD_BODY_RADIUS_M = float(os.environ.get("ORBITGUARD_DEFAULT_HBR_M", 10.0))

# --- Physical constants (WGS-84 / EGM-96) ---------------------------------
EARTH_MU_KM3_S2 = 398600.4418
EARTH_RADIUS_KM = 6378.137
EARTH_J2 = 1.08262668e-3

# --- Propagation ---------------------------------------------------------
DEFAULT_WINDOW_HOURS = float(os.environ.get("ORBITGUARD_WINDOW_HOURS", 72))
DEFAULT_STEP_SECONDS = float(os.environ.get("ORBITGUARD_STEP_SECONDS", 60))

# --- Conjunction screening -------------------------------------------------
# Any pair whose closest approach is below this distance is flagged.
DEFAULT_THRESHOLD_KM = float(os.environ.get("ORBITGUARD_THRESHOLD_KM", 25))

# Below this distance, treat as "same physical object" (e.g. docked modules) not a real conjunction.
MIN_MEANINGFUL_DISTANCE_KM = float(os.environ.get("ORBITGUARD_MIN_DISTANCE_KM", 0.5))

# Safety cap so a demo run against a huge catalog doesn't hang the API.
MAX_OBJECTS_PER_RUN = int(os.environ.get("ORBITGUARD_MAX_OBJECTS", 60))

# --- Risk scoring ----------------------------------------------------------
# Risk score blends how close the approach is (relative to the threshold)
# with how fast the objects are closing (more energy = more damage
# potential in an actual collision). Weights must sum to 1.0.
RISK_DISTANCE_WEIGHT = 0.7
RISK_VELOCITY_WEIGHT = 0.3
# Relative velocity (km/s) that maps to a "maximum" velocity risk contribution.
# Typical LEO relative velocities for crossing orbits top out around 14-15 km/s.
RISK_VELOCITY_REFERENCE_KMPS = 15.0

# --- Environment, Security & CORS ------------------------------------------
ENVIRONMENT = os.environ.get("ORBITGUARD_ENV", "development").strip().lower()
API_KEY = os.environ.get("ORBITGUARD_API_KEY", "").strip()
MAX_CDM_BYTES = int(os.environ.get("ORBITGUARD_MAX_CDM_BYTES", 524288))  # 512 KB
RATE_LIMIT_PER_MIN = int(os.environ.get("ORBITGUARD_RATE_LIMIT_PER_MIN", 120))

_DEFAULT_ORIGINS = (
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:5174,http://127.0.0.1:5174"
)
_RAW_ORIGINS = os.environ.get("ORBITGUARD_CORS_ORIGINS", _DEFAULT_ORIGINS)
FRONTEND_ORIGINS = [o.strip() for o in _RAW_ORIGINS.split(",") if o.strip()]


def validate_runtime_config() -> None:
    """Fail clearly on insecure or invalid runtime configuration."""
    if ENVIRONMENT not in ("development", "production", "test"):
        raise ValueError(f"Unsupported ORBITGUARD_ENV '{ENVIRONMENT}'. Expected development, production, or test.")
    if any(o == "*" for o in FRONTEND_ORIGINS):
        raise ValueError("Wildcard '*' is not permitted in ORBITGUARD_CORS_ORIGINS.")
    if not FRONTEND_ORIGINS:
        raise ValueError("ORBITGUARD_CORS_ORIGINS must specify at least one explicit origin.")
    if ENVIRONMENT == "production":
        if not API_KEY or len(API_KEY) < 16:
            raise ValueError("ORBITGUARD_API_KEY (>= 16 chars) is required when ORBITGUARD_ENV=production.")
