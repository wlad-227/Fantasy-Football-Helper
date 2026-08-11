"""Deterministic explanation engine.

Produces reasons from actual calculated evidence only — no LLM call in
tonight's core path (MVP prompt rule #10). `NoopResearchProvider` is the
seam the future LLM/research layer will slot into; the statistical model
still decides fantasy-point impact, never the research layer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from app.domain.entities import CanonicalPlayer, PlayerDistribution
from app.optimizer.lineup_optimizer import OptimizationResult


class ResearchProvider(Protocol):
    """Future seam for an evidence-extraction/research layer (Architecture
    §9). It may only ever *inform* an explanation — never set fantasy
    points directly.
    """

    def get_signals(self, player_id: UUID) -> list[dict]: ...


class NoopResearchProvider:
    """Tonight's implementation: no research signals are ingested, so none
    are fabricated.
    """

    def get_signals(self, player_id: UUID) -> list[dict]:
        return []


@dataclass
class ExplanationResult:
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _position_of(player: CanonicalPlayer) -> str:
    return player.position.value if player.position else "FLEX"


def explain_recommendation(
    optimization: OptimizationResult,
    distributions: dict[UUID, PlayerDistribution],
    research_provider: ResearchProvider | None = None,
) -> ExplanationResult:
    research_provider = research_provider or NoopResearchProvider()
    reasons: list[str] = []
    warnings: list[str] = []

    recommended_players = optimization.recommended.assignment.starter_players()
    recommended_ids = {p.player_id for p in recommended_players}

    if optimization.alternatives:
        alt = optimization.alternatives[0]
        alt_players = alt.assignment.starter_players()
        alt_ids = {p.player_id for p in alt_players}

        added = [p for p in recommended_players if p.player_id not in alt_ids]
        dropped_by_pos: dict[str, list[CanonicalPlayer]] = {}
        for p in alt_players:
            if p.player_id not in recommended_ids:
                dropped_by_pos.setdefault(_position_of(p), []).append(p)

        for add_player in added:
            add_dist = distributions[add_player.player_id]
            pool = dropped_by_pos.get(_position_of(add_player)) or [
                p for lst in dropped_by_pos.values() for p in lst
            ]
            partner = pool.pop(0) if pool else None

            if partner is not None:
                partner_dist = distributions.get(partner.player_id)
                bits: list[str] = []
                if partner_dist:
                    if add_dist.fantasy_mean > partner_dist.fantasy_mean:
                        bits.append(
                            f"projects for {add_dist.fantasy_mean:.1f} pts vs "
                            f"{partner_dist.fantasy_mean:.1f} for {partner.full_name}"
                        )
                    if add_dist.fantasy_p80 > partner_dist.fantasy_p80:
                        bits.append(
                            f"higher ceiling ({add_dist.fantasy_p80:.1f} P80 vs "
                            f"{partner_dist.fantasy_p80:.1f})"
                        )
                    if add_dist.fantasy_std_dev < partner_dist.fantasy_std_dev:
                        bits.append("lower volatility, protecting the projected edge")
                reason = f"Start {add_player.full_name} over {partner.full_name}"
                reason += (": " + "; ".join(bits)) if bits else " based on the simulated matchup."
                reasons.append(reason)
            else:
                reasons.append(
                    f"Start {add_player.full_name}: projects for {add_dist.fantasy_mean:.1f} pts "
                    f"(floor {add_dist.fantasy_p20:.1f} / ceiling {add_dist.fantasy_p80:.1f})."
                )
    else:
        reasons.append("This is the only legal lineup available from the supplied roster.")

    if optimization.win_probability_available:
        rec_wp = optimization.recommended.win_probability or 0.0
        if optimization.alternatives and optimization.alternatives[0].win_probability is not None:
            alt_wp = optimization.alternatives[0].win_probability
            reasons.append(
                f"Matchup simulation gives the recommended lineup a {rec_wp * 100:.1f}% "
                f"win probability, {((rec_wp - alt_wp) * 100):+.1f} percentage points versus "
                "the next-best alternative."
            )
        else:
            reasons.append(
                f"Matchup simulation gives this lineup a {rec_wp * 100:.1f}% win probability."
            )
        if optimization.decision_impact_pp is not None and abs(optimization.decision_impact_pp) < 1.0:
            warnings.append(
                "The recommended lineup and the next-best alternative are close "
                f"({optimization.decision_impact_pp:+.1f} percentage points) — treat this as a "
                "near-tie, not a confident edge."
            )
    else:
        warnings.append(
            "No opponent roster supplied — win probability is unavailable/provisional. "
            "The recommendation maximizes projected mean/median points instead."
        )

    for player in recommended_players:
        dist = distributions.get(player.player_id)
        if dist and dist.data_warning:
            warnings.append(dist.data_warning)
        if research_provider.get_signals(player.player_id):
            # Seam for future research signals; tonight's NoopResearchProvider
            # never returns any, so this branch never fires yet.
            pass  # pragma: no cover

    warnings.append(
        "This is a transparent historical baseline (BaselineComponentProjector v0.1), "
        "not a production model. It does not yet incorporate live injury, weather, "
        "betting-market, or news intelligence."
    )

    return ExplanationResult(reasons=reasons, warnings=warnings)
