from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every value is overridable by environment variable."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "RxPulse"
    environment: str = "development"
    database_url: str = "sqlite:///./rxpulse.db"

    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 480

    # Inventory / forecasting defaults. Per-drug values override these.
    default_lead_time_days: int = 7
    default_service_level: float = 0.95
    forecast_horizon_days: int = 30
    expiry_alert_days: int = 90

    # Optional: only needed once the assistant module is implemented.
    anthropic_api_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
