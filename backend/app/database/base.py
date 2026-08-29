"""
SQLAlchemy 2.0 Declarative Base.
Provides the foundational base class for all IDP database models.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """
    Base class for all SQLAlchemy declarative models in the application.
    """
    pass
