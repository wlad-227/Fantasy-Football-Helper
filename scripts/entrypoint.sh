#!/usr/bin/env sh
# Container entrypoint: run migrations, seed the bundled demo data if the
# database is empty, then launch Streamlit. Safe to run on every container
# start — both steps are idempotent.
set -e

echo "Running Alembic migrations..."
alembic upgrade head

if [ "${SEED_DEMO_ON_START:-true}" = "true" ]; then
  echo "Seeding bundled demo dataset (idempotent)..."
  python scripts/seed_demo.py || echo "Demo seed failed non-fatally; app will still start."
fi

echo "Starting Streamlit..."
exec streamlit run app/ui/streamlit_app.py --server.port=8501 --server.address=0.0.0.0
