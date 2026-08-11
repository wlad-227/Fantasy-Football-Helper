"""One-off developer tool: pulls a curated slice of real nflverse data and
writes it into data/demo/ as flat CSVs, so the bundled demo dataset is real
historical data rather than synthetic fixtures.

This script is NOT part of the app's runtime path — `scripts/seed_demo.py`
loads the CSVs this script produces, with no network dependency. Re-run
this manually only if you want to refresh/expand the bundled demo season.
"""
from __future__ import annotations

import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.domain.entities import SUPPORTED_POSITIONS

DEMO_SEASON = 2025
DEMO_DIR = Path(__file__).resolve().parents[1] / "data" / "demo"
TOP_N_PER_POSITION = {"QB": 24, "RB": 40, "WR": 50, "TE": 24}


def main() -> None:
    import nflreadpy as nfl

    print(f"Loading nflverse player master + {DEMO_SEASON} weekly stats...")
    players_df = nfl.load_players()
    stats_df = nfl.load_player_stats(seasons=[DEMO_SEASON], summary_level="week")
    stats_df = stats_df.filter(pl.col("season_type") == "REG")

    supported = {p.value for p in SUPPORTED_POSITIONS}
    stats_df = stats_df.filter(pl.col("position").is_in(list(supported)))

    # Rank players within position by total PPR points across the season to
    # pick a realistic, fantasy-relevant pool instead of every practice-squad
    # name nflverse tracks.
    totals = (
        stats_df.group_by(["player_id", "position"])
        .agg(pl.col("fantasy_points_ppr").sum().alias("season_ppr"))
        .sort("season_ppr", descending=True)
    )

    keep_ids: set[str] = set()
    for pos, n in TOP_N_PER_POSITION.items():
        pos_ids = totals.filter(pl.col("position") == pos).head(n)["player_id"].to_list()
        keep_ids.update(pos_ids)

    stats_df = stats_df.filter(pl.col("player_id").is_in(list(keep_ids)))
    players_df = players_df.filter(
        pl.col("gsis_id").is_in(list(keep_ids)) & pl.col("position").is_in(list(supported))
    )

    DEMO_DIR.mkdir(parents=True, exist_ok=True)

    players_out = players_df.select(
        [
            "gsis_id",
            "display_name",
            "first_name",
            "last_name",
            "position",
            "latest_team",
            "status",
        ]
    ).rename({"gsis_id": "player_id", "display_name": "full_name", "latest_team": "nfl_team"})
    players_out.write_csv(DEMO_DIR / "players.csv")

    stats_out = stats_df.select(
        [
            "player_id",
            "player_display_name",
            "position",
            "season",
            "week",
            "game_id",
            "team",
            "opponent_team",
            "attempts",
            "completions",
            "passing_yards",
            "passing_tds",
            "passing_interceptions",
            "carries",
            "rushing_yards",
            "rushing_tds",
            "receptions",
            "targets",
            "receiving_yards",
            "receiving_tds",
            "rushing_fumbles_lost",
            "receiving_fumbles_lost",
            "sack_fumbles_lost",
        ]
    ).rename({"attempts": "pass_attempts", "completions": "pass_completions"})
    stats_out.write_csv(DEMO_DIR / "player_week_stats.csv")

    print(f"Wrote {players_out.height} players -> {DEMO_DIR / 'players.csv'}")
    print(f"Wrote {stats_out.height} weekly stat rows -> {DEMO_DIR / 'player_week_stats.csv'}")

    # Pick a plausible, well-known user roster and opponent roster from the
    # top of the pool for a satisfying demo (mostly known 2025 skill players).
    top_by_pos = {
        pos: totals.filter(pl.col("position") == pos).head(12)["player_id"].to_list()
        for pos in ("QB", "RB", "WR", "TE")
    }
    name_by_id = {
        row["player_id"]: row["player_display_name"]
        for row in stats_df.select(["player_id", "player_display_name"]).unique().iter_rows(named=True)
    }

    def pick(pos: str, indices: list[int]) -> list[tuple[str, str]]:
        ids = top_by_pos[pos]
        return [(name_by_id[ids[i]], pos) for i in indices if i < len(ids)]

    user_roster = (
        pick("QB", [0])
        + pick("RB", [0, 1, 4])
        + pick("WR", [0, 1, 5])
        + pick("TE", [0, 3])
    )
    opponent_roster = (
        pick("QB", [1])
        + pick("RB", [2, 3, 6])
        + pick("WR", [2, 3, 7])
        + pick("TE", [1, 4])
    )

    with open(DEMO_DIR / "user_roster.csv", "w") as f:
        f.write("name,position\n")
        for name, pos in user_roster:
            f.write(f"{name},{pos}\n")

    with open(DEMO_DIR / "opponent_roster.csv", "w") as f:
        f.write("name,position\n")
        for name, pos in opponent_roster:
            f.write(f"{name},{pos}\n")

    print(f"Wrote demo rosters -> {DEMO_DIR / 'user_roster.csv'}, {DEMO_DIR / 'opponent_roster.csv'}")


if __name__ == "__main__":
    main()
