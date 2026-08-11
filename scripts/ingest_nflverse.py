#!/usr/bin/env python3
"""Ingest live nflverse data via nflreadpy. Falls back gracefully — if the
network/source is unavailable, this exits with a clear message and the app
still works from the bundled demo dataset (`scripts/seed_demo.py`).

Usage:
    python scripts/ingest_nflverse.py --seasons 2025 2024
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.db.session import get_session
from app.ingestion.nflverse import ingest_player_week_stats, ingest_players
from app.observability import configure_logging


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        default=settings.nflverse_default_seasons,
        help="Season(s) to ingest weekly stats for.",
    )
    args = parser.parse_args()

    with get_session() as session:
        players_result = ingest_players(session)
        if not players_result.success:
            print(f"Player ingestion failed: {players_result.error}")
            print("Falling back is safe — run scripts/seed_demo.py for a working demo.")
            sys.exit(1)
        print(f"Players upserted: {players_result.players_upserted}")

        stats_result = ingest_player_week_stats(session, args.seasons)
        if not stats_result.success:
            print(f"Stat ingestion failed: {stats_result.error}")
            sys.exit(1)
        print(f"Stat rows upserted: {stats_result.stats_upserted}")


if __name__ == "__main__":
    main()
