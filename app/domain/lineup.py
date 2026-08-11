"""Legal lineup enumeration.

Per the V1 architecture (§8), tonight's roster sizes are small enough that
enumerating every legal lineup is sufficient — no integer-programming
solver is needed until the problem scales up (waivers/DFS-size pools).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

from app.domain.entities import CanonicalPlayer, FLEX_ELIGIBLE_POSITIONS, Position
from app.domain.league import LeagueConfig

DIRECT_SLOT_POSITIONS: dict[str, Position] = {
    "QB": Position.QB,
    "RB": Position.RB,
    "WR": Position.WR,
    "TE": Position.TE,
}


@dataclass(frozen=True)
class LineupAssignment:
    """A single legal lineup: which player fills which slot, plus bench."""

    starters: tuple[tuple[str, CanonicalPlayer], ...]  # (slot_label, player)
    bench: tuple[CanonicalPlayer, ...]

    def starter_players(self) -> list[CanonicalPlayer]:
        return [p for _, p in self.starters]

    def key(self) -> frozenset[str]:
        """A stable identity for dedup/comparison: the set of starting
        player_ids, independent of which specific slot label each landed
        in (e.g. RB in FLEX vs RB in a direct RB slot is still "the same
        lineup" from a scoring standpoint).
        """
        return frozenset(str(p.player_id) for _, p in self.starters)


def enumerate_legal_lineups(
    roster: list[CanonicalPlayer], league: LeagueConfig
) -> list[LineupAssignment]:
    """Enumerate every legal starting lineup for `roster` under
    `league.starting_slots`. Unsupported slot types (K/DST) are ignored
    here — `LeagueConfig.unsupported_slot_warnings()` is how the caller
    surfaces that to the user instead of silently mis-scoring them.
    """
    slots = league.starting_slots
    direct_counts = {
        label: count
        for label, count in slots.items()
        if label in DIRECT_SLOT_POSITIONS and count > 0
    }
    flex_count = slots.get("FLEX", 0)

    pools: dict[Position, list[CanonicalPlayer]] = {pos: [] for pos in Position}
    for p in roster:
        if p.position is not None:
            pools[p.position].append(p)

    # Per-label combinations for direct slots (independent position pools).
    per_label_combos: list[list[tuple[CanonicalPlayer, ...]]] = []
    labels_in_order: list[str] = []
    for label, count in direct_counts.items():
        pos = DIRECT_SLOT_POSITIONS[label]
        pool = pools.get(pos, [])
        combos = list(itertools.combinations(pool, count)) if len(pool) >= count else []
        per_label_combos.append(combos)
        labels_in_order.append(label)

    if any(not combos for combos in per_label_combos) and direct_counts:
        return []  # not enough players at some required position

    results: list[LineupAssignment] = []

    for direct_choice in itertools.product(*per_label_combos) if per_label_combos else [()]:
        used: set = set()
        starters: list[tuple[str, CanonicalPlayer]] = []
        for label, combo in zip(labels_in_order, direct_choice):
            for player in combo:
                starters.append((label, player))
                used.add(player.player_id)

        if flex_count > 0:
            flex_pool = [
                p
                for p in roster
                if p.position in FLEX_ELIGIBLE_POSITIONS and p.player_id not in used
            ]
            if len(flex_pool) < flex_count:
                continue
            flex_combos = itertools.combinations(flex_pool, flex_count)
        else:
            flex_combos = [()]

        for flex_choice in flex_combos:
            all_used = set(used)
            full_starters = list(starters)
            for player in flex_choice:
                full_starters.append(("FLEX", player))
                all_used.add(player.player_id)
            bench = tuple(p for p in roster if p.player_id not in all_used)
            results.append(LineupAssignment(starters=tuple(full_starters), bench=bench))

    return results


def is_roster_sufficient(roster: list[CanonicalPlayer], league: LeagueConfig) -> bool:
    return len(enumerate_legal_lineups(roster, league)) > 0
