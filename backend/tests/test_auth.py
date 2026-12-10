"""Token handling and the production startup checks.

Most of these assert on refusals. The failure mode they guard against is silent:
a refresh token accepted as an access token still works, and a dev signing key
in production still signs valid tokens — for anyone who read the repo.
"""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core import security
from app.core.config import DEV_JWT_SECRET, Settings
from app.core.security import (
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
    verify_password_or_waste_time,
)
from app.core.config import settings


# --- tokens ---------------------------------------------------------------


def test_an_access_token_carries_its_role():
    claims = decode_token(create_access_token("dana@rxonhand.local", "pharmacist"), "access")
    assert claims["sub"] == "dana@rxonhand.local"
    assert claims["role"] == "pharmacist"
    assert claims["typ"] == "access"


def test_a_refresh_token_is_not_accepted_as_an_access_token():
    """The whole reason `typ` exists. Without this check the long-lived
    credential is directly usable against every authenticated endpoint."""
    refresh = create_refresh_token("dana@rxonhand.local")
    with pytest.raises(TokenError, match="access"):
        decode_token(refresh, "access")


def test_an_access_token_is_not_accepted_as_a_refresh_token():
    access = create_access_token("dana@rxonhand.local", "pharmacist")
    with pytest.raises(TokenError, match="refresh"):
        decode_token(access, "refresh")


def test_a_refresh_token_carries_no_role():
    """Roles must be re-read from the user row on refresh. A role baked into a
    14-day token means a demotion doesn't take effect for 14 days."""
    claims = decode_token(create_refresh_token("dana@rxonhand.local"), "refresh")
    assert "role" not in claims


def test_an_expired_token_is_rejected():
    expired = jwt.encode(
        {
            "sub": "dana@rxonhand.local",
            "typ": "access",
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(TokenError, match="expired"):
        decode_token(expired, "access")


def test_a_token_signed_with_another_key_is_rejected():
    forged = jwt.encode(
        {"sub": "dana@rxonhand.local", "typ": "access", "exp": datetime.now(UTC) + timedelta(hours=1)},
        "not-the-real-signing-key",
        algorithm="HS256",
    )
    with pytest.raises(TokenError, match="invalid"):
        decode_token(forged, "access")


# --- passwords ------------------------------------------------------------


def test_password_round_trip():
    hashed = hash_password("pharmacy123")
    assert verify_password("pharmacy123", hashed)
    assert not verify_password("pharmacy124", hashed)


def test_an_over_length_password_is_refused_rather_than_truncated():
    """bcrypt ignores everything past 72 bytes. Truncating silently would mean
    two different long passwords hashing the same."""
    with pytest.raises(ValueError, match="too long"):
        hash_password("x" * 73)


def test_a_missing_account_still_costs_a_bcrypt_round():
    """Guards login against user enumeration by timing."""
    assert verify_password_or_waste_time("anything", None) is False
    # The dummy hash must be a real bcrypt hash, or checkpw fails fast and the
    # timing difference comes straight back.
    assert security._dummy_hash().startswith("$2b$")
    assert verify_password("no-such-account", security._dummy_hash())


# --- production startup checks --------------------------------------------


def _prod(**overrides) -> dict:
    base = {
        "environment": "production",
        "jwt_secret": "x" * 48,
        "database_url": "postgresql+psycopg://u:p@db:5432/rxonhand",
        "cors_origins": ["https://rxonhand.example"],
    }
    base.update(overrides)
    return base


def test_production_settings_accept_a_sound_configuration():
    assert Settings(**_prod()).is_production


def test_production_refuses_the_development_signing_key():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(**_prod(jwt_secret=DEV_JWT_SECRET))


def test_production_refuses_a_short_signing_key():
    with pytest.raises(ValueError, match="32 characters"):
        Settings(**_prod(jwt_secret="tooshort"))


def test_production_refuses_a_cors_wildcard():
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(**_prod(cors_origins=["*"]))


def test_production_refuses_sqlite():
    with pytest.raises(ValueError, match="SQLite"):
        Settings(**_prod(database_url="sqlite:///./rxonhand.db"))


def test_development_tolerates_all_of_it():
    """None of the above should make local development annoying."""
    relaxed = Settings(
        environment="development",
        jwt_secret=DEV_JWT_SECRET,
        database_url="sqlite:///./rxonhand.db",
        cors_origins=["*"],
    )
    assert not relaxed.is_production


def test_cors_origins_parses_a_comma_separated_environment_variable(monkeypatch):
    """Must go through the environment, not a constructor kwarg.

    This test previously passed `cors_origins=` directly, which skips the env
    source entirely — and the env source was the broken part. pydantic-settings
    treats a list field as complex and json.loads() the raw value before any
    validator runs, so every container start died on CORS_ORIGINS.
    """
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")
    assert Settings().cors_origins == ["https://a.example", "https://b.example"]


def test_a_single_cors_origin_environment_variable_parses(monkeypatch):
    """The exact value docker-compose supplies by default."""
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:8080")
    assert Settings().cors_origins == ["http://localhost:8080"]


def test_settings_load_from_environment_the_way_a_container_supplies_them(monkeypatch):
    """A smoke test for the whole production env path. Every value here is a
    plain string, because that is all an env var can ever be."""
    for key, value in {
        "ENVIRONMENT": "production",
        "DATABASE_URL": "postgresql+psycopg://u:p@db:5432/rxonhand",
        "JWT_SECRET": "z" * 48,
        "CORS_ORIGINS": "https://rxonhand.example",
        "REDIS_URL": "redis://redis:6379/0",
        "TRUSTED_PROXY_HOPS": "2",
        "PUBLIC_RATE_LIMIT": "60",
    }.items():
        monkeypatch.setenv(key, value)

    loaded = Settings()
    assert loaded.is_production
    assert loaded.cors_origins == ["https://rxonhand.example"]
    assert loaded.trusted_proxy_hops == 2
    assert loaded.public_rate_limit == 60
