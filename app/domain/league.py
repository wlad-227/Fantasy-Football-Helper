"""League configuration: scoring rules and roster construction.

`starting_slots` is data, not code — the lineup/optimizer modules read it
rather than hard-coding "1 QB, 2 RB, ..." so a league with different
construction can be supported without touching business logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: Tonight's default roster construction (MVP prompt "STARTING LINEUP RULES").
DEFAULT_STARTING_SLOTS: dict[str, int] = {
    "QB": 1,
    "RB": 2,
    "WR": 2,
    "TE": 1,
    "FLEX": 1,
}

#: K/DST are explicitly out of scope tonight. If a league config requests
#: them we warn rather than silently mis-score.
UNSUPPORTED_SLOTS = {"K", "DST"}


@dataclass(frozen=True)
class ScoringSettings:
    """Point values applied per football-stat component. Defaults are the
    standard 1-PPR preset from the MVP prompt.
    """

    reception_points: float = 1.0
    pass_yd_points: float = 0.04
    pass_td_points: float = 4.0
    interception_points: float = -2.0
    rush_yd_points: float = 0.1
    rush_td_points: float = 6.0
    rec_yd_points: float = 0.1
    rec_td_points: float = 6.0
    fumble_points: float = -2.0


@dataclass(frozen=True)
class LeagueConfig:
    """Everything needed to turn football outcomes into fantasy points and
    to know what a legal lineup looks like for this league.
    """

    name: str
    season: int
    scoring: ScoringSettings = field(default_factory=ScoringSettings)
    starting_slots: dict[str, int] = field(
        default_factory=lambda: dict(DEFAULT_STARTING_SLOTS)
    )
    bench_slots: int = 6
    league_type: str = "redraft"
    platform: str = "manual"
    team_count: int | None = None
    superflex: bool = False

    def unsupported_slot_warnings(self) -> list[str]:
        """Non-fatal warnings for slot types tonight's MVP cannot score."""
        return [
            f"League config requests a '{slot}' slot, which the tonight MVP "
            "does not project or score. It will be ignored in lineup "
            "generation to avoid silently mis-scoring it."
            for slot in self.starting_slots
            if slot in UNSUPPORTED_SLOTS
        ]

    def flex_capable_slots(self) -> list[str]:
        return [s for s in self.starting_slots if s == "FLEX"]
