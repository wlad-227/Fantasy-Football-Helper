"""Canonical player identity resolver.

Resolution order (MVP prompt "Phase 1 Foundation" §C / Architecture §5):
1. exact provider external ID mapping
2. exact GSIS ID
3. normalized full name + position/team when available
4. controlled fuzzy/name matching only when unambiguous
5. fail visibly with candidate suggestions if ambiguous

Never silently merges uncertain identities — ambiguous or unresolved
lookups come back as a typed failure with candidates instead of a guess.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Player, PlayerExternalId
from app.domain.entities import CanonicalPlayer, Position

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
_FUZZY_CUTOFF = 0.86


def normalize_name(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"[^a-z0-9\s]", "", name)
    tokens = [t for t in name.split() if t not in _SUFFIXES]
    return " ".join(tokens)


@dataclass
class ResolutionResult:
    status: str  # "resolved" | "ambiguous" | "not_found"
    player: CanonicalPlayer | None = None
    candidates: list[CanonicalPlayer] = field(default_factory=list)
    method: str | None = None
    query: str = ""


def _to_canonical(row: Player) -> CanonicalPlayer:
    return CanonicalPlayer(
        player_id=row.id,
        full_name=row.full_name,
        position=Position(row.position) if row.position in Position.__members__ else None,
        nfl_team=row.nfl_team,
        gsis_id=row.gsis_id,
        active_status=row.active_status,
    )


def resolve_by_external_id(
    session: Session, provider: str, external_id: str
) -> ResolutionResult:
    row = session.execute(
        select(PlayerExternalId).where(
            PlayerExternalId.provider == provider,
            PlayerExternalId.external_id == external_id,
        )
    ).scalar_one_or_none()
    if row is None:
        return ResolutionResult(status="not_found", query=f"{provider}:{external_id}")
    player = session.get(Player, row.player_id)
    return ResolutionResult(
        status="resolved",
        player=_to_canonical(player),
        method="external_id",
        query=f"{provider}:{external_id}",
    )


def resolve_by_gsis(session: Session, gsis_id: str) -> ResolutionResult:
    row = session.execute(
        select(Player).where(Player.gsis_id == gsis_id)
    ).scalar_one_or_none()
    if row is None:
        return ResolutionResult(status="not_found", query=gsis_id)
    return ResolutionResult(
        status="resolved", player=_to_canonical(row), method="gsis_id", query=gsis_id
    )


def resolve_by_name(
    session: Session,
    full_name: str,
    position: str | None = None,
    team: str | None = None,
) -> ResolutionResult:
    """Exact normalized-name match, optionally narrowed by position/team;
    falls back to controlled fuzzy matching only if that yields exactly
    one unambiguous best candidate.
    """
    target_norm = normalize_name(full_name)
    all_players = list(session.execute(select(Player)).scalars().all())

    exact = [p for p in all_players if normalize_name(p.full_name) == target_norm]
    if position:
        pos_filtered = [p for p in exact if (p.position or "").upper() == position.upper()]
        if pos_filtered:
            exact = pos_filtered
    if team:
        team_filtered = [p for p in exact if (p.nfl_team or "").upper() == team.upper()]
        if team_filtered:
            exact = team_filtered

    if len(exact) == 1:
        return ResolutionResult(
            status="resolved",
            player=_to_canonical(exact[0]),
            method="exact_name",
            query=full_name,
        )
    if len(exact) > 1:
        return ResolutionResult(
            status="ambiguous",
            candidates=[_to_canonical(p) for p in exact],
            method="exact_name",
            query=full_name,
        )

    # No exact match: controlled fuzzy match over normalized names.
    candidates_pool = all_players
    if position:
        pos_pool = [p for p in candidates_pool if (p.position or "").upper() == position.upper()]
        if pos_pool:
            candidates_pool = pos_pool

    scored: list[tuple[float, Player]] = []
    for p in candidates_pool:
        ratio = difflib.SequenceMatcher(
            None, target_norm, normalize_name(p.full_name)
        ).ratio()
        if ratio >= _FUZZY_CUTOFF:
            scored.append((ratio, p))

    if not scored:
        return ResolutionResult(status="not_found", method="fuzzy", query=full_name)

    scored.sort(key=lambda t: t[0], reverse=True)
    top_score = scored[0][0]
    top_matches = [p for score, p in scored if score == top_score]
    if len(top_matches) == 1:
        return ResolutionResult(
            status="resolved",
            player=_to_canonical(top_matches[0]),
            method="fuzzy",
            query=full_name,
        )
    return ResolutionResult(
        status="ambiguous",
        candidates=[_to_canonical(p) for p in top_matches],
        method="fuzzy",
        query=full_name,
    )
