"""
Application Configuration Management using Pydantic Settings.
Loads and validates environment variables from .env and the host environment.
"""
from functools import lru_cache
from typing import List, Union
from pathlib import Path
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Base directory for resolving relative paths (e.g. backend root)
BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent

ALLOWED_JWT_ALGORITHMS = {"HS256", "HS384", "HS512"}
INSECURE_SECRET_DEFAULTS = {
    "development-insecure-secret-key-idp-2026-secure-32chars",
    "change-this-to-a-super-secret-key-minimum-32-chars-in-production",
    "secret",
    "changeme",
    "your-secret-key",
}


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
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=1440, ge=5, le=43200)  # 24 hours

    # -------------------------------------------------------------------------
    # Process-Local Rate Limiting Controls (Phase 17)
    # -------------------------------------------------------------------------
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MINUTE: int = Field(default=60, ge=1, le=2000)
    RATE_LIMIT_WRITE_PER_MINUTE: int = Field(default=120, ge=1, le=5000)
    RATE_LIMIT_SEARCH_PER_MINUTE: int = Field(default=240, ge=1, le=10000)
    RATE_LIMIT_EXPORT_PER_MINUTE: int = Field(default=60, ge=1, le=2000)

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
    MAX_UPLOAD_SIZE_MB: int = Field(default=25, ge=1, le=500)
    MAX_PDF_PAGES: int = Field(default=100, ge=1, le=2000)
    MAX_OCR_PAGES: int = Field(default=50, ge=1, le=500)
    MAX_IMAGE_PIXELS: int = Field(default=40_000_000, ge=1_000_000, le=250_000_000)
    MAX_STORAGE_CLEANUP_ATTEMPTS: int = Field(default=5, ge=1, le=50)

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
    OCR_TIMEOUT_SECONDS: float = Field(default=30.0, ge=1.0, le=300.0)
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
    AI_TIMEOUT_SECONDS: float = Field(default=30.0, ge=1.0, le=300.0)
    AI_MAX_RETRIES: int = Field(default=0, ge=0, le=5)
    AI_MAX_RESPONSE_BYTES: int = Field(default=1_048_576, ge=4096, le=20_971_520)
    AI_MAX_INPUT_CHARS: int = Field(default=9000, ge=500, le=100_000)
    AI_ALLOW_EXTERNAL_PROVIDERS: bool = False
    AI_REDACT_PII_FOR_EXTERNAL: bool = True
    AI_TRUSTED_LOCAL_HOSTS: Union[List[str], str] = ""
    AI_DEFAULT_MODE: str = "hybrid"

    # -------------------------------------------------------------------------
    # Background Processing Pipeline & Worker Configuration (Phase 14)
    # -------------------------------------------------------------------------
    WORKER_CONCURRENCY: int = Field(default=2, ge=1, le=32)
    JOB_MAX_ATTEMPTS: int = Field(default=3, ge=1, le=20)
    JOB_RETRY_BASE_DELAY_SECONDS: float = Field(default=5.0, ge=0.1, le=300.0)
    JOB_RETRY_MAX_DELAY_SECONDS: float = Field(default=120.0, ge=1.0, le=3600.0)
    JOB_POLL_INTERVAL_SECONDS: float = Field(default=1.0, ge=0.05, le=60.0)
    WORKER_HEARTBEAT_INTERVAL_SECONDS: float = Field(default=10.0, ge=0.0, le=600.0)
    JOB_LEASE_TIMEOUT_SECONDS: float = Field(default=120.0, ge=5.0, le=3600.0)

    # -------------------------------------------------------------------------
    # Structured Data Export Configuration (Phase 16)
    # -------------------------------------------------------------------------
    EXPORT_SCHEMA_VERSION: str = "1.0.0"
    EXPORT_MAX_DOCUMENTS: int = Field(default=250, ge=1, le=5000)
    EXPORT_MAX_RECORDS: int = Field(default=10000, ge=1, le=50000)
    EXPORT_MAX_BYTES: int = Field(default=10_485_760, ge=65_536, le=104_857_600)
    EXPORT_MAX_EVIDENCE_LENGTH: int = Field(default=180, ge=32, le=1000)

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

    @field_validator("AI_TRUSTED_LOCAL_HOSTS", mode="before")
    @classmethod
    def parse_trusted_local_hosts(cls, value: Union[str, List[str]]) -> List[str]:
        """Parses comma-separated list of explicitly trusted private/local AI hostnames or IPs."""
        if isinstance(value, str):
            return [h.strip().lower() for h in value.split(",") if h.strip()]
        return [str(h).strip().lower() for h in value if str(h).strip()]

    @model_validator(mode="after")
    def validate_security_and_operational_bounds(self) -> "Settings":
        """Enforces cryptographic, production secret, and operational safety invariants."""
        algo = (self.ALGORITHM or "").strip().upper()
        if algo not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"Unsupported JWT signing algorithm '{self.ALGORITHM}'. Allowed: {sorted(ALLOWED_JWT_ALGORITHMS)}"
            )
        self.ALGORITHM = algo

        secret = (self.SECRET_KEY or "").strip()
        if not secret:
            raise ValueError("SECRET_KEY cannot be empty.")

        env = (self.APP_ENV or "development").strip().lower()
        if env == "production":
            if secret in INSECURE_SECRET_DEFAULTS or len(secret) < 32:
                raise ValueError(
                    "Production APP_ENV=production requires a strong non-default SECRET_KEY of at least 32 characters."
                )
            if self.DEBUG:
                raise ValueError("DEBUG must be False when APP_ENV=production.")
            if any(origin.strip() == "*" for origin in self.CORS_ORIGINS):
                raise ValueError("CORS_ORIGINS cannot contain wildcard '*' when APP_ENV=production.")

        if self.JOB_RETRY_MAX_DELAY_SECONDS < self.JOB_RETRY_BASE_DELAY_SECONDS:
            raise ValueError("JOB_RETRY_MAX_DELAY_SECONDS must be >= JOB_RETRY_BASE_DELAY_SECONDS.")

        if self.WORKER_HEARTBEAT_INTERVAL_SECONDS >= self.JOB_LEASE_TIMEOUT_SECONDS:
            raise ValueError("WORKER_HEARTBEAT_INTERVAL_SECONDS must be strictly less than JOB_LEASE_TIMEOUT_SECONDS.")

        return self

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
