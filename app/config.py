"""Central configuration and named domain constants."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BASE_DIR / "data" / "raw"
CLEAN_DIR = BASE_DIR / "data" / "clean"
DB_PATH = Path(os.environ.get("APP_DB_PATH", str(BASE_DIR / "data" / "app.db")))
STATIC_DIR = Path(__file__).resolve().parent / "static"

# Configurable as-of date (defaults to latest billing month end: 2026-07-31)
DEFAULT_AS_OF_DATE = os.environ.get("AS_OF_DATE", "2026-07-31")

# Data-derived daily beat length (median 7 visits per BDM-day across 911 BDM-days)
DEFAULT_BEAT_LIMIT = 7

# Explicit GPS check-in constants (Phase 3 Q4 approved)
GPS_VERIFIED_RADIUS_M = 150.0
GPS_MAX_RADIUS_M = 250.0
GPS_MAX_ACCURACY_M = 100.0
NEIGHBOUR_RADIUS_M = 50.0
# Post-save "Nearby next" suggestion radius using stored outlet coordinates only
NEARBY_NEXT_RADIUS_M = 1500.0
