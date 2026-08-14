"""Application configuration loaded from environment / .env via pydantic-settings."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BASE_DIR / ".env",),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_NAME: str = "AI Interior Design & Vastu Optimization"
    DEBUG: bool = True
    SECRET_KEY: str = "dev-insecure-secret-change-me"
    ENVIRONMENT: str = "development"

    # Database
    DATABASE_URL: str = f"sqlite:///{BASE_DIR / 'data' / 'app.db'}"

    # Storage
    DATA_DIR: Path = BASE_DIR / "data"
    STORAGE_BACKEND: str = "local"
    S3_ENDPOINT_URL: str | None = None
    S3_ACCESS_KEY: str | None = None
    S3_SECRET_KEY: str | None = None
    S3_BUCKET: str | None = None

    # Jobs
    JOB_BACKEND: str = "thread"  # thread | celery
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"

    # Image generation
    IMAGE_PROVIDER: str = "diagram"  # diagram | replicate
    REPLICATE_API_TOKEN: str | None = None
    IMAGE_PROVIDER_MODEL: str = "black-forest-labs/flux-1.1-pro"
    IMAGE_PROVIDER_CONTROLNET_MODEL: str | None = None
    IMAGE_PROVIDER_QUALITY: str = "high"

    # LLM
    LLM_PROVIDER: str = "template"  # template | openai | ollama
    OPENAI_API_KEY: str | None = None
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2"

    # CV
    DETECTION_MODEL: str = "yolo26n-seg.pt"
    DETECTION_DEVICE: str = "cpu"
    DETECTION_CONF: float = 0.25
    USE_DEPTH_ANYTHING: bool = False
    MODELS_DIR: Path = BASE_DIR / "models"

    # Vastu
    VASTU_DEFAULT_STRICTNESS: str = "balanced"  # soft | balanced | strict

    # Session
    SESSION_COOKIE_NAME: str = "aiv_session"
    SESSION_MAX_AGE: int = 60 * 60 * 24 * 7  # 7 days

    # Pipeline defaults
    LAYOUTS_PER_PROJECT: int = 6
    MAX_UPLOAD_IMAGES: int = 8
    MAX_UPLOAD_BYTES: int = 20 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp")

    @property
    def vastu_weight(self) -> float:
        return {"soft": 0.35, "balanced": 0.6, "strict": 0.85}.get(
            self.VASTU_DEFAULT_STRICTNESS, 0.6
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
