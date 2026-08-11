#!/usr/bin/env python3
"""Seed the bundled demo dataset (players, weekly stats, league, rosters).

Idempotent — safe to run repeatedly against the same database. This is the
tested local fallback that lets the app work with zero network access.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.session import get_session
from app.ingestion.demo_data import load_all
from app.observability import configure_logging


def main() -> None:
    configure_logging()
    with get_session() as session:
        result = load_all(session)

    print(f"Players loaded:   {result.players_loaded}")
    print(f"Stat rows loaded: {result.stats_loaded}")
    print(f"Demo league_id:   {result.league_id}")
    print(f"User roster:      {len(result.user_player_ids)} players resolved")
    print(f"Opponent roster:  {len(result.opponent_player_ids)} players resolved")
    if result.unresolved:
        print(f"WARNING — unresolved names: {result.unresolved}")


if __name__ == "__main__":
    main()
