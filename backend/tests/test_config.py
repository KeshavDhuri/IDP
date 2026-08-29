"""
Unit tests for Configuration Management (app.core.config).
"""
from app.core.config import Settings, get_settings


def test_settings_initialization():
    """Verify that settings load with valid defaults and environment overrides."""
    settings = get_settings()
    assert settings.APP_NAME == "Intelligent Document Processing System"
    assert settings.APP_ENV in ["development", "testing", "production"]
    assert settings.VERSION == "1.0.0"
    assert settings.API_V1_STR == "/api/v1"


def test_mysql_database_uri_generation():
    """Verify that the computed MySQL SQLAlchemy connection URI is formatted accurately."""
    settings = Settings(
        MYSQL_HOST="127.0.0.1",
        MYSQL_PORT=3306,
        MYSQL_DATABASE="test_idp_db",
        MYSQL_USER="test_user",
        MYSQL_PASSWORD="test_password",
    )
    expected_uri = "mysql+pymysql://test_user:test_password@127.0.0.1:3306/test_idp_db?charset=utf8mb4"
    assert settings.SQLALCHEMY_DATABASE_URI == expected_uri


def test_cors_origins_parsing():
    """Verify that comma-separated CORS strings are parsed into clean Python lists."""
    settings = Settings(CORS_ORIGINS="http://localhost:3000, http://example.com , https://app.example.com")
    assert isinstance(settings.CORS_ORIGINS, list)
    assert "http://localhost:3000" in settings.CORS_ORIGINS
    assert "http://example.com" in settings.CORS_ORIGINS
    assert "https://app.example.com" in settings.CORS_ORIGINS


def test_storage_directories_resolution():
    """Verify that storage directories resolve to valid absolute Paths."""
    settings = get_settings()
    storage_dir = settings.ABSOLUTE_STORAGE_DIR
    temp_dir = settings.ABSOLUTE_TEMP_DIR

    assert storage_dir.exists()
    assert storage_dir.is_dir()
    assert temp_dir.exists()
    assert temp_dir.is_dir()
