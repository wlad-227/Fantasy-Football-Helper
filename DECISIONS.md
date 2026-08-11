# Engineering decisions log

Per the build prompt's instruction to record ordinary engineering choices
here instead of asking, rather than blocking on them.

## Environment / stack
- **Python 3.11 for local dev, 3.12 in the Docker image.** The build
  sandbox ships Python 3.11.15 and no 3.12 interpreter; rather than fight
  the sandbox, `pyproject.toml` requires `>=3.11` so local dev/tests run
  as-is, while `Dockerfile` uses `python:3.12-slim` to match the prompt's
  recommended stack exactly for the shipped container.
- **`docker compose up --build` is unverified in this sandbox — blocked at
  image pull, not at the daemon.** The Docker daemon *does* start here
  (`dockerd`), and `docker compose config` validates the compose file, but
  pulling the `postgres:16` and `python:3.12-slim` base images fails: the
  sandbox's egress policy returns 403 for
  `production.cloudfront.docker.com:443` (Docker Hub's layer CDN). That is
  an environment network restriction, not a defect in the Dockerfile or
  compose file, and it cannot be worked around from inside the sandbox.
  What *was* verified instead is `scripts/entrypoint.sh` — the exact script
  the Dockerfile sets as its `ENTRYPOINT` — run directly against a local
  Postgres: it ran migrations, seeded demo data idempotently, and served
  Streamlit on 8501 (health check 200). So the container's startup logic is
  tested; only the image build/pull and container networking are not.
  Verify with `docker compose up --build` wherever image pulls are allowed.
- **The tested local fallback** (README "Option B"), fully exercised here:
  system PostgreSQL 16 (`service postgresql start`), a `.venv` with
  `pip install -e ".[dev]"`, `createdb ffh` + `createdb ffh_test`,
  `alembic upgrade head` from an empty database, `python scripts/seed_demo.py`
  (run repeatedly to confirm idempotency), the full `pytest` suite (27
  passed), and `streamlit run app/ui/streamlit_app.py` driven end-to-end in
  a real headless browser. These runs are the basis for the "tests pass" and
  "demo works" claims in the README.
- **psycopg3 (`psycopg[binary]`) over psycopg2**, since it's the
  SQLAlchemy 2.x-recommended driver and ships prebuilt wheels (no libpq
  headers needed in the container).

## Data
- **Demo dataset is real 2025 nflverse data, not synthetic fixtures.**
  Today's date is 2026-08-11 and the 2026 season has no weekly data yet;
  the full 2025 regular season (weeks 1-18) does. `scripts/build_demo_dataset.py`
  pulls a curated top-N-per-position pool (top 24 QB / 40 RB / 50 WR / 24
  TE by season PPR points) via `nflreadpy` and writes it to `data/demo/*.csv`,
  which is what ships in the repo and what `scripts/seed_demo.py` loads —
  no network access required at seed time.
- **`as_of_timestamp` for bulk historical ingestion is ingestion time**,
  not a per-game "when this became known" timestamp (nflverse doesn't
  expose that granularity for weekly boxscores). The no-look-ahead
  guarantee for projections is instead enforced by season/week ordering
  (`app/features/baseline_features.eligible_games`): a projection for
  (season, week) only ever uses strictly earlier (season, week) rows.
  This is a deliberate simplification of the bitemporal model described
  in the Architecture doc, sufficient for week-granularity historical/demo
  use; sub-day as-of precision matters once live in-week context
  (injuries, odds, weather) is added in a future phase.

## Domain
- **Player-point distributions are a symmetric-normal approximation**
  around the component-derived mean (`fantasy_median == fantasy_mean`),
  clipped at 0 for the floor. This is called out explicitly in the UI and
  README as an approximation, per the MVP prompt's explicit permission to
  do this "for tonight."
- **Team/game correlation uses one shared per-team Monte Carlo shock**
  (`TEAM_SHOCK_VARIANCE_FRACTION = 0.15` in `app/simulation/monte_carlo.py`)
  rather than a fitted correlation matrix, matching Architecture §7's
  "shared latent scenario variable" approach in its simplest form.
- **Opponent's own lineup is their highest-projected-mean legal lineup**,
  not something the optimizer treats as adversarially reactive. The
  optimizer only searches over *my* legal lineups for
  `argmax(win_probability)`; the opponent isn't simultaneously
  re-optimizing against me. This matches "redraft weekly lineup decision,"
  not a game-theoretic two-sided optimization, and keeps the search space
  tractable.
- **K/DST are out of scope tonight** (per the MVP prompt). If a league
  config requests them, `LeagueConfig.unsupported_slot_warnings()`
  surfaces a visible warning instead of silently mis-scoring an unmodeled
  position.

## Testing
- Integration/temporal tests use a dedicated `ffh_test` Postgres database
  (not the demo/dev `ffh` database), created once locally
  (`CREATE DATABASE ffh_test OWNER ffh;`) and torn down per-test via a
  rollback-only transaction fixture in `tests/conftest.py`. This keeps
  test runs isolated from and non-destructive to demo data.
