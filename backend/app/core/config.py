"""Runtime configuration.

Every value is overridable by environment variable. Two of them are load-bearing
for a public deploy and are validated rather than trusted:

- JWT_SECRET must not be the development placeholder outside development. A
  signing key committed to a public repo means anyone can mint a pharmacist
  token, and the failure is silent — everything works, for everyone.
- CORS_ORIGINS must be explicit. The wildcard that is convenient in development
  is, in production, permission for any site to drive this API with a logged-in
  pharmacist's browser.
"""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "RxOnHand"
    environment: str = "development"
    database_url: str = "sqlite:///./rxonhand.db"

    # --- auth -------------------------------------------------------------
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    # Short access tokens, long refresh tokens. A stolen access token expires
    # on its own; a stolen refresh token is the thing worth revoking, and
    # keeping them distinct is what makes revocation possible later.
    access_token_minutes: int = 60
    refresh_token_days: int = 14

    # --- exposure ---------------------------------------------------------
    # NoDecode is load-bearing. pydantic-settings treats a list field as a
    # "complex" type and runs json.loads() on the environment value inside the
    # env source, before any field validator runs — so CORS_ORIGINS=https://x
    # raised a JSON decode error and the validator below never saw it.
    # NoDecode hands the raw string to the validator instead.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3017", "http://127.0.0.1:3017"]
    )
    # Public lookup budget, per caller per minute.
    public_rate_limit: int = 60
    # Redis for the rate limiter. Unset falls back to in-process counting,
    # which is correct for exactly one worker and silently wrong beyond that.
    redis_url: str | None = None
    # How many proxies in front of this app append to X-Forwarded-For. 0 means
    # the socket address is the only trustworthy caller identity; behind one ALB
    # it is 1. Too high lets callers forge an identity and dodge the limit; too
    # low charges the whole internet to one bucket.
    trusted_proxy_hops: int = 0

    # --- inventory / forecasting defaults; per-drug values override these --
    default_lead_time_days: int = 7
    default_service_level: float = 0.95
    forecast_horizon_days: int = 30
    expiry_alert_days: int = 90

    # --- optional ---------------------------------------------------------
    anthropic_api_key: str | None = None
    openfda_base_url: str = "https://api.fda.gov"

    @property
    def is_production(self) -> bool:
        return self.environment.lower() not in ("development", "dev", "test", "local")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        """Accept CORS_ORIGINS as a comma-separated string, which is what a
        Docker env var or an ECS task definition will actually supply."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def refuse_unsafe_production(self) -> "Settings":
        if not self.is_production:
            return self

        problems = []
        if self.jwt_secret == DEV_JWT_SECRET:
            problems.append(
                "JWT_SECRET is still the development placeholder. Generate one with:\n"
                '    python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        elif len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET is shorter than 32 characters.")

        if "*" in self.cors_origins:
            problems.append("CORS_ORIGINS contains '*'. List the real origins instead.")

        if self.database_url.startswith("sqlite"):
            problems.append(
                "DATABASE_URL is SQLite. Point it at Postgres before serving real traffic."
            )

        if problems:
            joined = "\n  - ".join(problems)
            raise ValueError(
                f"Refusing to start in environment={self.environment!r}:\n  - {joined}"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
