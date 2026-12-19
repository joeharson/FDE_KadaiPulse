"""One-command runner for The Counter Conversation.

Usage:
    python run.py
    python run.py --as-of-date 2026-07-31 --port 8000
    python run.py --seed-only        # prepare clean data + SQLite DB without starting server
    python run.py --skip-install     # skip pip install check
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

MIN_PYTHON = (3, 11)
if sys.version_info < MIN_PYTHON:
    sys.stderr.write(
        "[run.py] Python %d.%d+ is required, but you are running Python %d.%d.%d.\n"
        % (MIN_PYTHON[0], MIN_PYTHON[1], sys.version_info[0], sys.version_info[1], sys.version_info[2])
    )
    sys.exit(1)

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
CLEAN_DIR = ROOT / "data" / "clean"
DB_PATH = Path(os.environ.get("APP_DB_PATH", str(ROOT / "data" / "app.db")))
REQ_FILE = ROOT / "requirements.txt"


def _stored_clean_as_of(clean_dir: Path) -> str | None:
    p = clean_dir / "phase2_summary.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("as_of_date")
    except Exception:
        return None


def _stored_db_as_of(db_path: Path) -> str | None:
    if not db_path.exists():
        return None
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("SELECT value FROM meta WHERE key='as_of_date'").fetchone()
        return row[0] if row else None
    except Exception:
        return None
    finally:
        conn.close()


def ensure_deps() -> None:
    needed = ["fastapi", "uvicorn", "pydantic"]
    missing = [pkg for pkg in needed if importlib.util.find_spec(pkg) is None]
    if not missing:
        return
    print(f"[run.py] Installing dependencies ({', '.join(missing)} missing)...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(REQ_FILE)])


def ensure_raw_data() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("bdms.csv", "outlets.csv", "billing-monthly.csv", "visit-log.csv"):
        dst = RAW_DIR / name
        src = ROOT / name
        if not dst.exists():
            if src.exists():
                dst.write_bytes(src.read_bytes())
                print(f"[run.py] Copied {name} -> data/raw/{name}")
            else:
                raise FileNotFoundError(f"Missing required raw data file: {dst}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Run The Counter Conversation")
    ap.add_argument("--as-of-date", default=os.environ.get("AS_OF_DATE", "2026-07-31"))
    ap.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--skip-install", action="store_true")
    ap.add_argument("--force-rebuild", action="store_true")
    ap.add_argument("--seed-only", action="store_true")
    args = ap.parse_args()

    os.environ["AS_OF_DATE"] = args.as_of_date
    os.chdir(ROOT)

    if not args.skip_install:
        ensure_deps()

    ensure_raw_data()

    # Step 1: Clean raw -> clean if missing or forced
    if args.force_rebuild or not (CLEAN_DIR / "outlets_clean.csv").exists():
        print("[run.py] Running cleaning pipeline (data/raw -> data/clean)...")
        from scripts.clean_data import run_pipeline
        run_pipeline(RAW_DIR, CLEAN_DIR)

    # Step 2: Build features + baseline priority scores if missing, forced, or as-of date changed
    clean_as_of = _stored_clean_as_of(CLEAN_DIR)
    need_features = (
        args.force_rebuild
        or not (CLEAN_DIR / "outlet_priority_ranking.csv").exists()
        or clean_as_of != args.as_of_date
    )
    if need_features:
        print(f"[run.py] Building features & scores as of {args.as_of_date} (was {clean_as_of or 'missing'})...")
        from scripts.build_features_and_score import build_all
        build_all(CLEAN_DIR, args.as_of_date)

    # Step 3: Seed SQLite DB (auto-reseeds reference tables when as-of date changes; preserves new_visits)
    db_as_of = _stored_db_as_of(DB_PATH)
    need_reseed = args.force_rebuild or need_features or db_as_of != args.as_of_date
    from app.db import seed_db
    info = seed_db(
        db_path=DB_PATH,
        clean_dir=CLEAN_DIR,
        as_of_date=args.as_of_date,
        force_reseed=need_reseed,
    )
    print(f"[run.py] DB ready: {info}")

    if args.seed_only:
        return

    print(f"[run.py] Starting server at http://127.0.0.1:{args.port} (as-of {args.as_of_date})")
    import uvicorn
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
