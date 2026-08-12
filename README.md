# Fantasy Football Helper (FFH) — Tonight MVP

FFH is a redraft fantasy-football roster evaluator and weekly lineup
optimizer. This is the **tonight MVP**: the smallest credible, playable
slice of the full [V1 architecture](#architecture-at-a-glance) — a
transparent statistical baseline, not a production ML system.

Given a league's scoring rules, your roster, and (optionally) your
opponent's roster, FFH recommends the legal starting lineup that maximizes
weekly win probability, with player-level floor/median/ceiling ranges, the
best alternative lineup, and a plain-language explanation of the decision.

> **Current context:** it's August 2026 and the 2026 NFL season hasn't
> produced weekly data yet. FFH ships with a **bundled demo dataset from
> the real, complete 2025 season** so it's fully playable today, while
> remaining ready to ingest 2026 data the moment it exists.

## Quick start

### Option A — Docker (recommended)

```bash
docker compose up --build
```

Then open **http://localhost:8501**. The container runs migrations,
seeds the bundled demo dataset, and starts Streamlit automatically. First
build can take a minute or two (installs numpy/polars/nflreadpy).

> **This exact path is unverified.** The sandbox this MVP was built in
> blocks Docker Hub image pulls (403 on Docker Hub's layer CDN), so
> `docker compose up --build` could not be completed there. The compose file
> validates and `scripts/entrypoint.sh` — the container's `ENTRYPOINT` — was
> verified directly (migrations → idempotent seed → Streamlit serving), but
> the image build and container networking were not. Option B below was run
> end to end and is the tested path. See [DECISIONS.md](DECISIONS.md).

### Option B — Local Python (tested fallback)

Requires a local PostgreSQL 16 server and Python 3.11+.

```bash
# 1. Create the databases (adjust for your local Postgres setup)
createuser ffh --pwprompt   # password: ffh_dev_password (or edit .env)
createdb ffh -O ffh
createdb ffh_test -O ffh    # only needed to run the test suite (step 6)

# 2. Install dependencies
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 3. Configure (defaults already match steps 1-2 above)
cp .env.example .env

# 4. Create the schema
alembic upgrade head

# 5. Seed the bundled demo data (idempotent — safe to re-run)
python scripts/seed_demo.py

# 6. Run the test suite (uses the separate ffh_test database from step 1)
pytest

# 7. Launch the app
streamlit run app/ui/streamlit_app.py
```

Open **http://localhost:8501**, click **"⚡ Load Demo League"** on the
About page, then go to **5. Analyze** and click **"Run Analysis"**.

## Deploy to Railway

Puts the app on a public HTTPS URL. Railway runs the app and PostgreSQL as
**two separate services** — `docker-compose.yml` is not used and is not needed
in production. Everything below is browser-only; no Railway CLI required.

### 1. Create the project from GitHub

1. Go to **https://railway.com/new** and sign in with GitHub.
2. Click **Deploy from GitHub repo**.
3. Pick **`wlad-227/Fantasy-Football-Helper`**. Authorize Railway for the repo
   if prompted.
4. Railway creates a service and starts the first build. It reads
   `railway.toml`, so it builds from the `Dockerfile` — you do **not** need to
   set a build or start command by hand.

### 2. Select the `main` branch

Once the changes are merged to `main`:

1. Open the app service → **Settings** → **Source**.
2. Set **Branch** to **`main`** (Railway may have selected the default branch
   already — confirm it says `main`).
3. Leave **Root Directory** empty and **Wait for CI** off.

### 3. Add PostgreSQL

1. In the project canvas, click **＋ Create** → **Database** →
   **Add PostgreSQL**.
2. Wait for the `Postgres` service to finish provisioning.

Railway attaches a persistent volume to this service, so your data survives
redeploys.

### 4. Link `DATABASE_URL` to the Postgres service

Do **not** paste a literal connection string — use a reference so Railway keeps
it correct if credentials rotate.

1. Open the **app** service (not Postgres) → **Variables**.
2. Click **＋ New Variable**.
3. Name: `DATABASE_URL`
4. Value: click **Add Reference** and choose the Postgres service's
   **`DATABASE_URL`**, or type the reference literally:
   ```
   ${{Postgres.DATABASE_URL}}
   ```
   (If you renamed the database service, use its name in place of `Postgres`.)
5. Click **Deploy** / **Apply changes**.

Railway hands out `postgresql://…`, which SQLAlchemy would otherwise resolve to
psycopg2 (not installed here). `app/config.py` rewrites the scheme to
`postgresql+psycopg://` automatically, so the Railway-provided value works
as-is — including a `?sslmode=require` suffix.

### 5. Migrations — nothing to configure

`scripts/entrypoint.sh` already runs, in order, on every container start:

1. `python scripts/wait_for_db.py` — waits up to 60s for Postgres to accept
   connections (Railway starts services independently, so the database may not
   be ready the instant the app boots);
2. `alembic upgrade head` — creates the schema on a fresh database, and is a
   no-op once already at head;
3. `python scripts/seed_demo.py` — idempotent demo seeding that never drops or
   resets existing data.

So a **Pre-Deploy Command is not required**. If you later run more than one
replica, move migrations out of the entrypoint into
**Settings → Deploy → Pre-Deploy Command** (`alembic upgrade head`) so replicas
can't race each other.

### 6. Generate a public domain

1. App service → **Settings** → **Networking**.
2. Under **Public Networking**, click **Generate Domain**.
3. Leave the port field empty — Railway injects `$PORT` and the app binds it
   (`0.0.0.0:$PORT`, falling back to `8501` locally). Only set a port manually
   if Railway asks; then use **8501**.

You get a URL like `https://fantasy-football-helper-production.up.railway.app`.

### 7. Verify the deployment

1. **Deploy logs** (app service → **Deployments** → latest) should show, in
   order: `Database reachable at …`, `Running Alembic migrations…`,
   `Seeding bundled demo dataset…`, `Starting Streamlit on 0.0.0.0:<port>…`.
2. **Healthcheck** — Railway polls `/_stcore/health` (set in `railway.toml`)
   and marks the deploy live only once it returns `200 ok`. You can hit it
   yourself: `https://<your-domain>/_stcore/health` → `ok`.
3. **Use the app** — open the domain, click **"⚡ Load Demo League"**, go to
   **5. Analyze**, click **Run Analysis**, and confirm you get a recommended
   lineup with a win probability.

### Environment variables

| Variable | Required | Set by | Notes |
|---|---|---|---|
| `DATABASE_URL` | **Yes** | You, as `${{Postgres.DATABASE_URL}}` | Bare `postgresql://` is fine; the scheme is normalized automatically. |
| `PORT` | No | Railway, automatically | Do not set manually. Falls back to `8501` locally. |
| `SEED_DEMO_ON_START` | No | Optional | Defaults to `true`. Set `false` to skip demo seeding. |
| `MONTE_CARLO_DRAWS` | No | Optional | Defaults to `10000`. Lower it (e.g. `4000`) if you hit CPU limits. |

No secrets are stored in the repository — `DATABASE_URL` exists only as a
Railway variable reference.

### Troubleshooting

- **Crash loop, `ModuleNotFoundError: psycopg2`** — you're on a build predating
  the URL normalization in `app/config.py`; redeploy from `main`.
- **Healthcheck failing / 502** — confirm `DATABASE_URL` is set on the *app*
  service, not only on Postgres. The entrypoint exits deliberately if the
  database is unreachable after 60s; the deploy log names the host it tried.
- **Deploy times out on first boot** — the initial migration plus demo seed
  takes ~10-30s; `healthcheckTimeout` is already 300s in `railway.toml`.

## Using your own league/rosters instead of the demo

1. **2. League Settings** — name your league, pick season/week, and adjust
   scoring (defaults to standard 1-PPR). Click **Save**.
2. **3. My Roster** — paste one player per line as `Name,Position`
   (position is optional but resolves ambiguous names faster), or upload a
   CSV with `name,position` columns. Click **Resolve My Roster** and check
   the resolved/unresolved table — unresolved or ambiguous names are shown
   explicitly, never silently guessed.
3. **4. Opponent Roster** — same input, optional. Without it, FFH still
   recommends a lineup (maximizing projected points) but clearly labels
   weekly win probability as unavailable.
4. **5. Analyze** — click **Run Analysis**.

## What "Analyze" actually does

`app.services.analysis_service.analyze_week` orchestrates, in order:

1. Load the roster snapshot's canonical players (identity already resolved).
2. For each player, build recency-weighted + season-baseline football
   components from **only** historical games before the target week (no
   look-ahead), shrunk toward a position-level prior for small samples.
3. Apply league scoring to get a central fantasy-point projection, and
   estimate volatility from historical fantasy outcomes (falling back to a
   position-level pool, then a fixed constant, if a player's own sample
   is too thin).
4. Enumerate every legal lineup the roster can form.
5. Monte Carlo-simulate each candidate lineup (10,000 draws by default,
   fixed seed) against the opponent's best lineup, with a lightweight
   shared per-team "shock" so teammates aren't treated as fully independent.
6. Pick `argmax(win_probability)` (or `argmax(mean)` with no opponent),
   compute the top 3 alternatives and `decision_impact_pp`.
7. Persist the projection run + lineup recommendation to Postgres.
8. Generate a deterministic, evidence-only explanation (no LLM call).

## Repository map

```
app/
  ui/streamlit_app.py        Streamlit UI — thin, calls AnalysisService only
  domain/                    Pure business logic: entities, scoring, lineup rules
  db/                        SQLAlchemy models, session, repositories (incl. as-of queries)
  identity/resolver.py       Canonical player identity resolution
  ingestion/                 nflverse live ingestion + bundled demo dataset loader
  features/baseline_features.py   Recency weighting, blending, shrinkage
  projections/baseline.py    BaselineComponentProjector v0.1
  simulation/monte_carlo.py  Monte Carlo matchup simulation
  optimizer/lineup_optimizer.py   Legal-lineup enumeration + selection
  explanations/deterministic.py   Evidence-only explanation engine
  services/analysis_service.py    The one orchestration entrypoint the UI calls
alembic/                     Migrations (source of truth for schema changes)
data/demo/                   Bundled real 2025-season CSV data (see below)
scripts/
  entrypoint.sh               Container start: wait for DB -> migrate -> seed -> Streamlit
  wait_for_db.py              Blocks until Postgres accepts connections (Railway)
  seed_demo.py                Load the bundled demo dataset (idempotent, offline)
  ingest_nflverse.py          Pull live nflverse data (graceful network fallback)
  build_demo_dataset.py       Dev-only: regenerates data/demo/*.csv from nflverse
tests/{unit,integration,temporal}/
Dockerfile                   Production image (used by both compose and Railway)
docker-compose.yml           LOCAL ONLY — Railway runs app + Postgres as separate services
railway.toml                 Railway build/healthcheck/replica settings
```

## Tests

```bash
pytest                 # all tests
pytest tests/unit      # pure logic, no DB
pytest -k monte_carlo  # one area
```

37 tests currently pass, covering (per the MVP's required list): default
PPR scoring, legal lineup generation incl. FLEX eligibility, canonical
ID/name resolution incl. ambiguous-name failure, as-of temporal queries,
baseline projector look-ahead exclusion, small-sample projection fallback,
Monte Carlo seed reproducibility, optimizer win-probability selection, and
a full demo end-to-end analysis.

Integration/temporal tests need the separate `ffh_test` database created in
step 1 above (see [DECISIONS.md](DECISIONS.md) for why it's separate). Without
it, those 8 tests error out with a connection failure while the 19 pure-logic
tests still pass — if you see that, create `ffh_test` and re-run.

## Data source and fallback

- **Primary:** `scripts/ingest_nflverse.py` pulls live data via
  [`nflreadpy`](https://github.com/nflverse/nflreadpy) (validated against
  the installed 0.1.x API). Fails gracefully — network/library errors
  print a clear message and exit non-zero rather than corrupting data.
- **Fallback (what ships and what the demo uses):**
  `data/demo/*.csv` — real 2025 regular-season data (weeks 1-18) for the
  ~140 most fantasy-relevant QB/RB/WR/TE players, built once via
  `scripts/build_demo_dataset.py` and committed to the repo. `seed_demo.py`
  loads these with zero network calls.

## Limitations of the baseline projection (read before trusting this too much)

- **BaselineComponentProjector v0.1** is a transparent recency-weighted /
  season-baseline blend with position-level shrinkage — not a trained ML
  model. It does not know about injuries, weather, betting lines, coaching
  changes, or beat-reporter news. Those are explicit non-goals tonight.
- Player fantasy-point distributions are approximated as **symmetric
  normal** around the central projection (so `fantasy_median ==
  fantasy_mean`), clipped at 0 for the floor. Real fantasy scoring is
  right-skewed; this is a documented simplification, not a claim of
  statistical rigor.
- Same-team correlation in the Monte Carlo simulation uses one shared
  per-team random shock, not a fitted correlation matrix.
- The opponent's lineup is assumed to be their own highest-mean legal
  lineup — the optimizer does not model a simultaneously-reactive opponent.
- K/DST are not modeled; a league config requesting them gets a visible
  warning instead of a silently wrong score.

## Next 5 highest-value steps toward full FFH V1

In roughly the order the [V1 Architecture](#architecture-at-a-glance) doc
prioritizes them:

1. **Real correlation + usage-based simulation** — replace the shared
   per-team shock with team/game latent scenario draws (pace, game script)
   that allocate opportunity across players, per Architecture §7.
2. **Live current-week context** — injury/practice reports, odds, weather,
   depth-chart changes, each with `event_timestamp`/`as_of_timestamp`, feeding
   an actual availability/workload model (Architecture §6.1, §3.3).
3. **Position-specific usage + efficiency models** — decompose fantasy
   production into attempts/targets/share (usage) and yards-per-opportunity
   (efficiency) before scoring, rather than blending historical fantasy
   output directly (Architecture §6.2-§6.4).
4. **A real platform adapter (Sleeper first)** — read-only, no API token
   required, while keeping the domain provider-neutral (Architecture §3.1).
5. **Model evaluation / backtesting harness** — rolling-origin validation
   comparing the baseline against season-average/recent-average naive
   baselines, tracking calibration of P20/P80 coverage and win-probability
   accuracy (Architecture §13, Data Dictionary #28).

## Architecture at a glance

This MVP intentionally implements a subset of
`Fantasy Football Helper — V1 Architecture v0.1`, preserving its seams:

- **Modular monolith**, Python-first, Postgres-backed — no microservices,
  no Redis, no workflow orchestrator tonight (all deferred per the MVP
  prompt, all still addable later without a rewrite).
- **Canonical player identity** (`players.id`) is separate from provider
  IDs (`player_external_ids`) from day one.
- **`event_timestamp` / `as_of_timestamp`** on every mutable-context table,
  with a reusable "latest row as of T" repository helper
  (`app.db.repositories.latest_as_of`) that later mutable tables (injuries,
  odds, weather) can reuse directly.
- **Football components before fantasy points** — `StatComponents` is
  projected first; `app.domain.scoring` is the only place league scoring
  is applied, and vendor fantasy-point fields are never treated as truth.
- **Distributions, not point estimates** — every player projection carries
  mean/median/P20/P80/std-dev.
- **`NoopResearchProvider`** is a real `Protocol` seam for the future
  LLM/research layer (Architecture §9) — nothing in tonight's core
  scoring/projection path depends on an LLM call.

See [DECISIONS.md](DECISIONS.md) for the specific engineering calls made
without asking, and why.
