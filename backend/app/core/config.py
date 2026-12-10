from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]
_repo_parent = BASE_DIR.parent
# In the backend-only Docker image, WORKDIR is /app and the repo root is not mounted.
if _repo_parent == Path(_repo_parent.anchor) or not (_repo_parent / "docker-compose.yml").is_file():
    PROJECT_ROOT = BASE_DIR
else:
    PROJECT_ROOT = _repo_parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    APP_NAME: str = "CreditGuard AI"
    APP_TAGLINE: str = "Intelligent Credit Risk Assessment & Monitoring"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api"

    JWT_SECRET_KEY: str = "dev-only-insecure-secret-change-in-production-env"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    # Default PostgreSQL URL; overridden by DATABASE_URL in .env or environment
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'creditguard_local.db').as_posix()}"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    MODEL_ARTIFACTS_DIR: str = str(PROJECT_ROOT / "model_artifacts")
    DATASETS_DIR: str = str(PROJECT_ROOT / "datasets")
    REPORTS_DIR: str = str(PROJECT_ROOT / "reports")

    # Configurable decision-support thresholds (NOT regulatory/banking standards)
    RISK_THRESHOLD_LOW_MAX: float = 0.30
    RISK_THRESHOLD_MEDIUM_MAX: float = 0.65
    ANOMALY_CONTAMINATION: float = 0.05
    DRIFT_PSI_WARNING: float = 0.10
    DRIFT_PSI_ALERT: float = 0.25
    BLOCK_SELF_REVIEW: bool = True

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        """Accept Render/Heroku postgres:// URLs and ensure psycopg2 SQLAlchemy driver."""
        if not isinstance(value, str):
            return value
        url = value.strip()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        if url.startswith("postgresql://") and not url.startswith("postgresql+psycopg2://"):
            url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def model_artifacts_path(self) -> Path:
        p = Path(self.MODEL_ARTIFACTS_DIR)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def datasets_path(self) -> Path:
        p = Path(self.DATASETS_DIR)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def reports_path(self) -> Path:
        p = Path(self.REPORTS_DIR)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
