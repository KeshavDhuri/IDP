"""
Database Engine, Session Factory, and Dependency.
Manages connection pooling, session lifecycle, and provides get_db for FastAPI.
"""
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.core.config import get_settings

settings = get_settings()

# Configure SQLAlchemy engine with MySQL-tailored connection pooling
engine = create_engine(
    settings.SQLALCHEMY_DATABASE_URI,
    pool_pre_ping=True,      # Tests connection liveness before checking out of pool
    pool_recycle=3600,       # Recycles connections every hour to prevent stale MySQL timeouts
    pool_size=10,            # Base pool size of persistent connections
    max_overflow=20,         # Maximum overflow connections for spike traffic
    echo=False,              # Set to True for verbose SQL query logging if debugging
)

# Session factory for generating thread-local database sessions
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that provides a transactional database session per request.
    Ensures sessions are closed properly when the request finishes.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
