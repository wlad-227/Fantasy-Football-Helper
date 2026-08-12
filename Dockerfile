FROM python:3.12-slim

WORKDIR /app

# psycopg[binary] ships its own libpq, so no extra system packages needed
# for the DB driver. Keep the image otherwise minimal.
COPY pyproject.toml ./
COPY app ./app
COPY scripts ./scripts
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY data ./data
COPY README.md ./README.md

RUN pip install --no-cache-dir -e .

# Local/compose default; Railway overrides via $PORT at runtime.
EXPOSE 8501

COPY scripts/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
