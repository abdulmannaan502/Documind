"""Declarative base for all SQLAlchemy ORM models.

Importing this module alone does not register any models with
``Base.metadata`` — see :mod:`app.db.base_models` for the import
mechanism that makes ``create_all()`` aware of every model.
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class every ORM model inherits from."""
