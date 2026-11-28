"""
Application Configuration Management using Pydantic Settings.
Loads and validates environment variables from .env and the host environment.
"""
from functools import lru_cache
from typing import List, Union
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Base directory for resolving relative paths (e.g. backend root)
BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """
    Central application settings schema.
    Provides type-safe access to environment variables.
    """
    # -------------------------------------------------------------------------
    # Application Info
    # -------------------------------------------------------------------------
    APP_NAME: str = "Intelligent Document Processing System"
    APP_ENV: str = "development"
    APP_PORT: int = 8000
    DEBUG: bool = True
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    # -------------------------------------------------------------------------
    # Security & JWT Authentication
    # -------------------------------------------------------------------------
    SECRET_KEY: str = "development-insecure-secret-key-idp-2026-secure-32chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    # -------------------------------------------------------------------------
    # MySQL Database Configuration
    # -------------------------------------------------------------------------
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_DATABASE: str = "idp_db"
    MYSQL_USER: str = "idp_user"
    MYSQL_PASSWORD: str = "idp_password"
    MYSQL_ROOT_PASSWORD: str = "root_password"

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        """
        Constructs the MySQL database connection string using PyMySQL.
        Format: mysql+pymysql://<user>:<password>@<host>:<port>/<database>?charset=utf8mb4
        """
        return (
            f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DATABASE}?charset=utf8mb4"
        )

    # -------------------------------------------------------------------------
    # File Storage Configuration
    # -------------------------------------------------------------------------
    STORAGE_DIR: str = "storage/uploads"
    TEMP_DIR: str = "storage/temp"
    MAX_UPLOAD_SIZE_MB: int = 25

    @property
    def ABSOLUTE_STORAGE_DIR(self) -> Path:
        """Returns the resolved absolute path to the uploaded files directory."""
        path = BACKEND_ROOT / self.STORAGE_DIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def ABSOLUTE_TEMP_DIR(self) -> Path:
        """Returns the resolved absolute path to the temporary processing directory."""
        path = BACKEND_ROOT / self.TEMP_DIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    # -------------------------------------------------------------------------
    # OCR & Extraction Configuration
    # -------------------------------------------------------------------------
    OCR_ENGINE: str = "tesseract"
    TESSERACT_CMD: str = ""
    OCR_ENABLED: bool = True
    OCR_LANGUAGE: str = "eng"
    MIN_NATIVE_TEXT_LENGTH: int = 50
    DEFAULT_CONFIDENCE_THRESHOLD: float = 0.70

    # -------------------------------------------------------------------------
    # Optional AI Provider Configuration (Disabled by Default)
    # -------------------------------------------------------------------------
    AI_EXTRACTION_ENABLED: bool = False
    AI_PROVIDER: str = "null"
    AI_MODEL: str = ""
    AI_BASE_URL: str = ""
    AI_API_KEY: str = ""
    AI_TIMEOUT_SECONDS: float = 30.0
    AI_MAX_RETRIES: int = 0
    AI_ALLOW_EXTERNAL_PROVIDERS: bool = False
    AI_REDACT_PII_FOR_EXTERNAL: bool = True
    AI_DEFAULT_MODE: str = "hybrid"

    # -------------------------------------------------------------------------
    # Background Processing Pipeline & Worker Configuration (Phase 14)
    # -------------------------------------------------------------------------
    WORKER_CONCURRENCY: int = 2
    JOB_MAX_ATTEMPTS: int = 3
    JOB_RETRY_BASE_DELAY_SECONDS: float = 5.0
    JOB_RETRY_MAX_DELAY_SECONDS: float = 120.0
    JOB_POLL_INTERVAL_SECONDS: float = 1.0
    WORKER_HEARTBEAT_INTERVAL_SECONDS: float = 10.0
    JOB_LEASE_TIMEOUT_SECONDS: float = 120.0

    # -------------------------------------------------------------------------
    # CORS (Cross-Origin Resource Sharing)
    # -------------------------------------------------------------------------
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Union[str, List[str]]) -> List[str]:
        """Parses comma-separated string into a list of allowed origins."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    # Configuration metadata
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT.parent / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    """
    Returns a cached singleton instance of Settings.
    Ensures settings are only read and parsed once during application lifecycle.
    """
    return Settings()
