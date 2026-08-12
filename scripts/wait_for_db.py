#!/usr/bin/env python3
"""Block until the configured PostgreSQL database accepts connections.

Needed because Railway starts the app and PostgreSQL as independent
services with no equivalent of docker-compose's
``depends_on: condition: service_healthy``. Without this, the first
``alembic upgrade head`` of a fresh deploy can race Postgres coming up and
crash the container into a restart loop.

Exits 0 as soon as a connection succeeds, or 1 once the timeout is spent.
Never prints credentials — only host:port/database.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import settings

TIMEOUT_SECONDS = 60
RETRY_DELAY_SECONDS = 2
#: Per-attempt libpq connect timeout. Without this, an unroutable host (as
#: opposed to one actively refusing connections) blocks in TCP connect for far
#: longer than TIMEOUT_SECONDS, so the loop below could never honour its own
#: deadline and the container would hang instead of failing loudly.
CONNECT_TIMEOUT_SECONDS = 5


def _safe_target(url: str) -> str:
    """host:port/database, with any username/password stripped out."""
    try:
        parsed = make_url(url)
        host = parsed.host or "?"
        port = parsed.port or 5432
        return f"{host}:{port}/{parsed.database or '?'}"
    except Exception:
        return "<unparseable database url>"


def main() -> int:
    target = _safe_target(settings.database_url)
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )

    deadline = time.monotonic() + TIMEOUT_SECONDS
    attempt = 0
    last_error: Exception | None = None

    while time.monotonic() < deadline:
        attempt += 1
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            print(f"Database reachable at {target} (attempt {attempt}).")
            return 0
        except Exception as exc:  # noqa: BLE001 - any driver error means "not ready yet"
            last_error = exc
            print(f"Database not ready at {target} (attempt {attempt}); retrying...")
            time.sleep(RETRY_DELAY_SECONDS)

    print(
        f"ERROR: database at {target} did not accept connections within "
        f"{TIMEOUT_SECONDS}s. Last error: {type(last_error).__name__}: {last_error}"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
