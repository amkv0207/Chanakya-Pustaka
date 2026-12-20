from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings loaded from .env."""

    APP_NAME: str = "Chanakya Pustaka"
    APP_ENV: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str
    DATABASE_URL: str
    PREVIEW_PAGES_LIMIT: int = 5
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()