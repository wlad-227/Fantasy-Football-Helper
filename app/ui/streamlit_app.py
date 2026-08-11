"""FFH Streamlit UI — a thin presentation layer.

Every button here calls into `app.services.analysis_service` (or the
identity resolver / demo loader directly for roster entry). No SQL,
scoring math, or simulation logic lives in this file — see the MVP
prompt's "SERVICE LAYER" rule.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import streamlit as st

from app.config import settings
from app.db.repositories import get_or_create_league_config
from app.db.session import get_session
from app.domain.league import DEFAULT_STARTING_SLOTS, UNSUPPORTED_SLOTS
from app.identity.resolver import resolve_by_name
from app.ingestion.demo_data import load_all as load_demo_all
from app.observability import configure_logging
from app.services.analysis_service import (
    InsufficientRosterError,
    analyze_week,
    build_roster_snapshot,
)

configure_logging()
st.set_page_config(page_title="Fantasy Football Helper — MVP", layout="wide")

PAGES = [
    "1. About / Demo",
    "2. League Settings",
    "3. My Roster",
    "4. Opponent Roster",
    "5. Analyze",
]


def _init_state() -> None:
    defaults = {
        "league_id": None,
        "league_name": "My League",
        "season": 2025,
        "week": 10,
        "scoring": {
            "reception_points": 1.0,
            "pass_yd_points": 0.04,
            "pass_td_points": 4.0,
            "interception_points": -2.0,
            "rush_yd_points": 0.1,
            "rush_td_points": 6.0,
            "rec_yd_points": 0.1,
            "rec_td_points": 6.0,
            "fumble_points": -2.0,
        },
        "include_k": False,
        "include_dst": False,
        "user_roster_text": "",
        "opponent_roster_text": "",
        "user_resolved": [],
        "user_unresolved": [],
        "opponent_resolved": [],
        "opponent_unresolved": [],
        "analysis": None,
        "analysis_error": None,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _parse_roster_text(text: str) -> list[tuple[str, str | None]]:
    """Parse "Name,POS" lines (POS optional) into (name, position) pairs."""
    rows: list[tuple[str, str | None]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        name = parts[0]
        position = parts[1].upper() if len(parts) > 1 and parts[1] else None
        if name:
            rows.append((name, position))
    return rows


def _resolve_roster(rows: list[tuple[str, str | None]]) -> tuple[list[dict], list[str]]:
    resolved: list[dict] = []
    unresolved: list[str] = []
    with get_session() as session:
        for name, position in rows:
            result = resolve_by_name(session, name, position=position)
            if result.status == "resolved" and result.player:
                p = result.player
                resolved.append(
                    {
                        "player_id": str(p.player_id),
                        "full_name": p.full_name,
                        "position": p.position.value if p.position else None,
                        "nfl_team": p.nfl_team,
                    }
                )
            elif result.status == "ambiguous":
                candidates = ", ".join(c.full_name for c in result.candidates)
                unresolved.append(f"{name} — ambiguous, candidates: {candidates}")
            else:
                unresolved.append(f"{name} — not found")
    return resolved, unresolved


def page_about() -> None:
    st.title("🏈 Fantasy Football Helper — Tonight MVP")
    st.info(
        "This is the FFH **tonight MVP baseline** — a transparent statistical model, "
        "not a production system. It does not yet include live injury, weather, "
        "betting-market, or news intelligence. Projections use historical demo data "
        "(2025 season) since the 2026 season has not produced weekly data yet."
    )
    st.markdown(
        "**Workflow:** load the bundled demo league (one click) or configure your own "
        "league and rosters using the steps in the sidebar, then run **Analyze**."
    )
    if st.button("⚡ Load Demo League", type="primary"):
        with get_session() as session:
            result = load_demo_all(session)
        st.session_state["league_id"] = result.league_id
        st.session_state["league_name"] = "FFH Demo League"
        st.session_state["season"] = 2025
        st.session_state["week"] = 10
        st.session_state["user_resolved"] = _ids_to_resolved(result.user_player_ids)
        st.session_state["opponent_resolved"] = _ids_to_resolved(result.opponent_player_ids)
        st.session_state["user_unresolved"] = result.unresolved
        st.success(
            f"Demo loaded: {result.players_loaded} players, {result.stats_loaded} weekly "
            f"stat rows, {len(result.user_player_ids)} user roster players, "
            f"{len(result.opponent_player_ids)} opponent roster players. "
            "Go to **5. Analyze** in the sidebar to run it."
        )


def _ids_to_resolved(player_ids: list[str]) -> list[dict]:
    from app.db.repositories import get_players_by_ids

    with get_session() as session:
        rows = get_players_by_ids(session, [uuid.UUID(pid) for pid in player_ids])
        return [
            {
                "player_id": str(row.id),
                "full_name": row.full_name,
                "position": row.position,
                "nfl_team": row.nfl_team,
            }
            for row in rows.values()
        ]


def page_league_settings() -> None:
    st.title("League Settings")
    st.session_state["league_name"] = st.text_input(
        "League name", value=st.session_state["league_name"]
    )
    col1, col2 = st.columns(2)
    with col1:
        st.session_state["season"] = st.number_input(
            "Season", min_value=2000, max_value=2100, value=int(st.session_state["season"])
        )
    with col2:
        st.session_state["week"] = st.number_input(
            "Target week", min_value=1, max_value=22, value=int(st.session_state["week"])
        )

    st.subheader("Scoring (default: 1-PPR)")
    scoring = st.session_state["scoring"]
    cols = st.columns(3)
    labels = [
        ("reception_points", "Reception"),
        ("pass_yd_points", "Pass yard"),
        ("pass_td_points", "Pass TD"),
        ("interception_points", "Interception"),
        ("rush_yd_points", "Rush yard"),
        ("rush_td_points", "Rush TD"),
        ("rec_yd_points", "Rec yard"),
        ("rec_td_points", "Rec TD"),
        ("fumble_points", "Fumble lost"),
    ]
    for i, (key, label) in enumerate(labels):
        with cols[i % 3]:
            scoring[key] = st.number_input(label, value=float(scoring[key]), step=0.01, key=f"scoring_{key}")

    st.subheader("Starting slots")
    st.write(dict(DEFAULT_STARTING_SLOTS))
    st.caption(
        "Tonight's MVP uses a fixed 1 QB / 2 RB / 2 WR / 1 TE / 1 FLEX construction. "
        "K/DST are not projected or scored this MVP."
    )
    st.session_state["include_k"] = st.checkbox(
        "My real league includes K", value=st.session_state["include_k"]
    )
    st.session_state["include_dst"] = st.checkbox(
        "My real league includes DST", value=st.session_state["include_dst"]
    )
    if st.session_state["include_k"] or st.session_state["include_dst"]:
        st.warning(
            "K/DST slots are not supported by tonight's MVP baseline. They will be "
            "ignored in lineup generation rather than silently mis-scored."
        )

    if st.button("Save League Settings", type="primary"):
        starting_slots = dict(DEFAULT_STARTING_SLOTS)
        if st.session_state["include_k"]:
            starting_slots["K"] = 1
        if st.session_state["include_dst"]:
            starting_slots["DST"] = 1
        with get_session() as session:
            league = get_or_create_league_config(
                session,
                name=st.session_state["league_name"],
                season=int(st.session_state["season"]),
                platform="manual",
                league_type="redraft",
                team_count=None,
                starting_slots=starting_slots,
                bench_slots=6,
                superflex=False,
                **scoring,
            )
            st.session_state["league_id"] = str(league.id)
        st.success(f"Saved league '{st.session_state['league_name']}'.")


def _roster_page(title: str, state_prefix: str, required: bool) -> None:
    st.title(title)
    st.caption(
        "Paste one player per line as `Name,Position` (position optional but helps "
        "disambiguate), e.g.\n\nJosh Allen,QB\nBreece Hall,RB"
    )
    text_key = f"{state_prefix}_roster_text"
    st.session_state[text_key] = st.text_area(
        "Roster", value=st.session_state[text_key], height=200, key=f"{text_key}_input"
    )
    uploaded = st.file_uploader("...or upload a CSV (columns: name, position)", type=["csv"], key=f"{state_prefix}_csv")
    if uploaded is not None:
        st.session_state[text_key] = uploaded.getvalue().decode("utf-8")

    if st.button(f"Resolve {title}", key=f"{state_prefix}_resolve"):
        rows = _parse_roster_text(st.session_state[text_key])
        resolved, unresolved = _resolve_roster(rows)
        st.session_state[f"{state_prefix}_resolved"] = resolved
        st.session_state[f"{state_prefix}_unresolved"] = unresolved

    resolved = st.session_state[f"{state_prefix}_resolved"]
    unresolved = st.session_state[f"{state_prefix}_unresolved"]
    if resolved:
        st.subheader("Resolved players")
        st.table(
            [{"Name": p["full_name"], "Position": p["position"], "Team": p["nfl_team"]} for p in resolved]
        )
    if unresolved:
        st.subheader("⚠️ Unresolved / ambiguous")
        for u in unresolved:
            st.warning(u)
    if not resolved and required:
        st.info("Enter a roster to continue, or load the demo league from page 1.")


def page_my_roster() -> None:
    _roster_page("My Roster", "user", required=True)


def page_opponent_roster() -> None:
    st.title("Opponent Roster")
    st.caption("Optional — without it, win probability is unavailable/provisional.")
    _roster_page("Opponent Roster", "opponent", required=False)


def page_analyze() -> None:
    st.title("Analyze")

    if not st.session_state["league_id"]:
        st.error("Save league settings (page 2) or load the demo league (page 1) first.")
        return
    if not st.session_state["user_resolved"]:
        st.error("Resolve your roster (page 3) or load the demo league (page 1) first.")
        return

    if st.button("🔮 Run Analysis", type="primary"):
        league_id = uuid.UUID(st.session_state["league_id"])
        user_ids = [uuid.UUID(p["player_id"]) for p in st.session_state["user_resolved"]]
        opponent_ids = [uuid.UUID(p["player_id"]) for p in st.session_state["opponent_resolved"]]
        as_of = datetime.now(timezone.utc)

        try:
            with get_session() as session:
                snapshot = build_roster_snapshot(
                    session,
                    league_id=league_id,
                    fantasy_team_key="my_team",
                    fantasy_opponent_team_key="opponent" if opponent_ids else None,
                    season=int(st.session_state["season"]),
                    week=int(st.session_state["week"]),
                    user_player_ids=user_ids,
                    opponent_player_ids=opponent_ids,
                    as_of=as_of,
                )
                snapshot_id = snapshot.id

            with get_session() as session:
                analysis = analyze_week(
                    session,
                    league_id=league_id,
                    roster_snapshot_id=snapshot_id,
                    season=int(st.session_state["season"]),
                    week=int(st.session_state["week"]),
                    as_of=as_of,
                    simulation_count=settings.monte_carlo_draws,
                    random_seed=settings.random_seed,
                )
            st.session_state["analysis"] = analysis
            st.session_state["analysis_error"] = None
        except InsufficientRosterError as exc:
            st.session_state["analysis"] = None
            st.session_state["analysis_error"] = str(exc)

    if st.session_state["analysis_error"]:
        st.error(st.session_state["analysis_error"])

    analysis = st.session_state["analysis"]
    if not analysis:
        return

    st.success(f"Analysis complete for {analysis.league_name} — Season {analysis.season}, Week {analysis.week}")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Projected Median", f"{analysis.recommended_lineup.team_median:.1f}")
    col2.metric("Floor (P20)", f"{analysis.recommended_lineup.team_p20:.1f}")
    col3.metric("Ceiling (P80)", f"{analysis.recommended_lineup.team_p80:.1f}")
    if analysis.win_probability_available:
        col4.metric("Win Probability", f"{analysis.recommended_lineup.win_probability * 100:.1f}%")
    else:
        col4.metric("Win Probability", "N/A — no opponent")

    if analysis.win_probability_available:
        st.metric("Expected Margin", f"{analysis.recommended_lineup.expected_margin:+.1f} pts")
    if analysis.decision_impact_pp is not None:
        st.metric("Decision Impact vs. next-best alternative", f"{analysis.decision_impact_pp:+.1f} pp")

    st.subheader("✅ Recommended Starting Lineup")
    st.table(
        [{"Slot": slot, "Player": p.full_name, "Position": p.position.value if p.position else "-"} for slot, p in analysis.recommended_lineup.starters]
    )

    st.subheader("Bench")
    st.write(", ".join(p.full_name for p in analysis.bench) or "—")

    st.subheader("📊 Player Projections")
    rows = []
    for row in analysis.player_rows:
        d = row.distribution
        rows.append(
            {
                "Player": row.player.full_name,
                "Pos": row.player.position.value if row.player.position else "-",
                "Team": "Opponent" if row.is_opponent else "Mine",
                "Starter": "✅" if row.is_starter else "",
                "Mean": round(d.fantasy_mean, 1),
                "Median": round(d.fantasy_median, 1),
                "P20 Floor": round(d.fantasy_p20, 1),
                "P80 Ceiling": round(d.fantasy_p80, 1),
                "Std Dev": round(d.fantasy_std_dev, 1),
                "Confidence": d.confidence,
            }
        )
    st.dataframe(rows, use_container_width=True)

    if analysis.alternatives:
        st.subheader("Top Alternative Lineups")
        for i, alt in enumerate(analysis.alternatives, start=1):
            wp = f"{alt.win_probability * 100:.1f}%" if alt.win_probability is not None else "N/A"
            with st.expander(f"Alternative {i} — mean {alt.team_mean:.1f} pts, win prob {wp}"):
                st.table([{"Slot": slot, "Player": p.full_name} for slot, p in alt.starters])

    st.subheader("Why this lineup")
    for reason in analysis.reasons:
        st.write(f"- {reason}")

    st.subheader("⚠️ Warnings / Data Freshness")
    for warning in analysis.warnings:
        st.warning(warning)

    st.caption(
        f"Model version: **{analysis.model_version}** · "
        f"Projection as-of: **{analysis.projection_as_of.isoformat()}** · "
        f"Simulation draws: **{analysis.simulation_count}** (seed {analysis.random_seed})"
    )


def main() -> None:
    _init_state()
    page = st.sidebar.radio("Steps", PAGES)
    st.sidebar.markdown("---")
    st.sidebar.caption("FFH Tonight MVP · BaselineComponentProjector v0.1")

    if page == PAGES[0]:
        page_about()
    elif page == PAGES[1]:
        page_league_settings()
    elif page == PAGES[2]:
        page_my_roster()
    elif page == PAGES[3]:
        page_opponent_roster()
    elif page == PAGES[4]:
        page_analyze()


main()
