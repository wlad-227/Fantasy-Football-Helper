"""Core domain value objects.

These are plain, persistence-agnostic dataclasses. The domain layer never
imports SQLAlchemy models or platform-specific (ESPN/Sleeper/etc.) types —
that boundary is what lets the eventual API/worker layers and additional
platform adapters plug in without rewriting business logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from uuid import UUID


class Position(str, Enum):
    QB = "QB"
    RB = "RB"
    WR = "WR"
    TE = "TE"
    K = "K"
    DST = "DST"


class RosterSlot(str, Enum):
    QB = "QB"
    RB = "RB"
    WR = "WR"
    TE = "TE"
    FLEX = "FLEX"
    BENCH = "BENCH"


FLEX_ELIGIBLE_POSITIONS = (Position.RB, Position.WR, Position.TE)

# Positions tonight's baseline projector supports. K/DST are explicitly
# unsupported this MVP (see MVP prompt "STARTING LINEUP RULES").
SUPPORTED_POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE)


@dataclass(frozen=True)
class CanonicalPlayer:
    """A resolved player identity. `player_id` is the only ID the
    predictive domain is allowed to use; provider/source IDs never leak
    past the identity resolver.
    """

    player_id: UUID
    full_name: str
    position: Position | None
    nfl_team: str | None
    gsis_id: str | None = None
    active_status: str | None = None


@dataclass(frozen=True)
class StatComponents:
    """Football-stat components for one player-game (or a projected
    equivalent). Values are ``None`` when unknown, never coerced to 0 —
    "missing data is unknown, not zero" per the MVP's non-negotiable rules.
    """

    pass_attempts: float | None = None
    pass_completions: float | None = None
    pass_yards: float | None = None
    pass_tds: float | None = None
    interceptions: float | None = None
    rush_attempts: float | None = None
    rush_yards: float | None = None
    rush_tds: float | None = None
    receptions: float | None = None
    targets: float | None = None
    receiving_yards: float | None = None
    receiving_tds: float | None = None
    fumbles_lost: float | None = None

    def as_dict(self) -> dict[str, float | None]:
        return {
            "pass_attempts": self.pass_attempts,
            "pass_completions": self.pass_completions,
            "pass_yards": self.pass_yards,
            "pass_tds": self.pass_tds,
            "interceptions": self.interceptions,
            "rush_attempts": self.rush_attempts,
            "rush_yards": self.rush_yards,
            "rush_tds": self.rush_tds,
            "receptions": self.receptions,
            "targets": self.targets,
            "receiving_yards": self.receiving_yards,
            "receiving_tds": self.receiving_tds,
            "fumbles_lost": self.fumbles_lost,
        }

    def filled(self, zero_for_none: bool = True) -> "StatComponents":
        """Return a copy with ``None`` fields replaced by 0.0. Used only at
        the final scoring step, never earlier, so "unknown" and "observed
        zero" stay distinct as long as possible.
        """
        d = {k: (v if v is not None else 0.0) for k, v in self.as_dict().items()}
        return StatComponents(**d)


@dataclass(frozen=True)
class PlayerDistribution:
    """A player's projected fantasy-point distribution. Never present as
    certainty — P20/P80 are floor/ceiling ranges, not guarantees.
    """

    player_id: UUID
    fantasy_mean: float
    fantasy_median: float
    fantasy_p20: float
    fantasy_p80: float
    fantasy_std_dev: float
    component_projection: StatComponents
    confidence: str | None = None
    model_version: str = ""
    projection_as_of: datetime | None = None
    data_warning: str | None = None


@dataclass(frozen=True)
class RosterEntry:
    """One player slotted onto a fantasy roster (starter or bench)."""

    player: CanonicalPlayer
    is_opponent: bool = False
    slot: RosterSlot | None = None


@dataclass
class Roster:
    entries: list[RosterEntry] = field(default_factory=list)

    def players(self) -> list[CanonicalPlayer]:
        return [e.player for e in self.entries]
