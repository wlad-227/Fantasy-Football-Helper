"""DATABASE_URL scheme normalization for managed Postgres hosts.

Railway/Heroku/Render hand out `postgresql://...` or legacy `postgres://...`,
both of which SQLAlchemy resolves to psycopg2 — a driver this project does not
install. Without rewriting, the app and Alembic both die at startup.
"""
import pytest

from app.config import Settings, normalize_database_url

_PSYCOPG = "postgresql+psycopg://"


@pytest.mark.parametrize(
    "raw,expected",
    [
        # Railway's standard form.
        ("postgresql://u:p@host:5432/db", f"{_PSYCOPG}u:p@host:5432/db"),
        # Legacy Heroku-style scheme, which SQLAlchemy rejects outright.
        ("postgres://u:p@host:5432/db", f"{_PSYCOPG}u:p@host:5432/db"),
        # Query strings (e.g. managed hosts requiring TLS) must survive intact.
        (
            "postgresql://u:p@host:5432/db?sslmode=require",
            f"{_PSYCOPG}u:p@host:5432/db?sslmode=require",
        ),
    ],
)
def test_bare_postgres_schemes_are_rewritten_to_psycopg(raw, expected):
    assert normalize_database_url(raw) == expected


@pytest.mark.parametrize(
    "already_explicit",
    [
        "postgresql+psycopg://u:p@host:5432/db",
        "postgresql+psycopg2://u:p@host:5432/db",
        "sqlite:///local.db",
        "",
    ],
)
def test_urls_naming_a_driver_are_left_alone(already_explicit):
    assert normalize_database_url(already_explicit) == already_explicit


def test_password_and_host_are_preserved_exactly():
    """Rewriting must not corrupt credentials — a mangled password would
    surface as an opaque auth failure on deploy.
    """
    raw = "postgresql://ffh_user:s3cr3t%2Fpass@containers-us-west-1.railway.app:7432/railway"
    result = normalize_database_url(raw)
    assert result.startswith(_PSYCOPG)
    assert result.endswith("ffh_user:s3cr3t%2Fpass@containers-us-west-1.railway.app:7432/railway")


def test_settings_normalizes_railway_style_env_value():
    """The Settings validator is what both the app and Alembic rely on."""
    settings = Settings(database_url="postgresql://u:p@railway.internal:5432/railway")
    assert settings.database_url == f"{_PSYCOPG}u:p@railway.internal:5432/railway"


def test_settings_engine_url_is_usable_by_sqlalchemy():
    """A normalized URL must actually resolve to an installed dialect rather
    than raising ModuleNotFoundError/NoSuchModuleError at engine creation.
    """
    from sqlalchemy import create_engine

    settings = Settings(database_url="postgres://u:p@nonexistent-host:5432/db")
    engine = create_engine(settings.database_url)  # no connection attempted
    assert engine.dialect.driver == "psycopg"
