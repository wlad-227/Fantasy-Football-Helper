#!/usr/bin/env sh
# Container entrypoint: wait for Postgres, run migrations, seed the bundled
# demo data, then launch Streamlit. Every step is idempotent, so this is
# safe to run on each container start and on every Railway redeploy.
#
# Used identically by docker-compose (local) and Railway (production) — the
# only difference is that Railway injects DATABASE_URL and PORT.
set -e

# Railway assigns the public port at runtime; fall back to Streamlit's
# default for local/compose runs where PORT is not set.
PORT="${PORT:-8501}"

echo "Waiting for PostgreSQL to accept connections..."
python scripts/wait_for_db.py

echo "Running Alembic migrations..."
alembic upgrade head

# Idempotent: re-seeding an already-seeded database is a no-op, and this
# never drops or resets existing data. Set SEED_DEMO_ON_START=false to skip.
if [ "${SEED_DEMO_ON_START:-true}" = "true" ]; then
  echo "Seeding bundled demo dataset (idempotent)..."
  python scripts/seed_demo.py || echo "Demo seed failed non-fatally; app will still start."
fi

echo "Starting Streamlit on 0.0.0.0:${PORT}..."
exec streamlit run app/ui/streamlit_app.py \
  --server.port="${PORT}" \
  --server.address=0.0.0.0 \
  --server.headless=true \
  --browser.gatherUsageStats=false
