"""Shared pytest fixtures.

Sets DATABASE_URL to a dedicated test database *before* any `app.*` module
is imported, so `app.config.settings` and `app.db.session.engine` never
touch the real dev/demo database during a test run.
"""
from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://ffh:ffh_dev_password@localhost:5432/ffh_test",
)

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import models  # noqa: F401  (registers tables on Base.metadata)
from app.db.base import Base

TEST_DATABASE_URL = os.environ["DATABASE_URL"]


@pytest.fixture(scope="session")
def db_engine():
    engine = create_engine(TEST_DATABASE_URL)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    """A session bound to a transaction that's rolled back after each test,
    so tests never leak state into one another.
    """
    connection = db_engine.connect()
    transaction = connection.begin()
    session_factory = sessionmaker(bind=connection, expire_on_commit=False)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
