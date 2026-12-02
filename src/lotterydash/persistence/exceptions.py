"""Persistence-specific exceptions."""


class PersistenceError(RuntimeError):
    """Base persistence exception."""


class DatabaseConnectionError(PersistenceError):
    """Database connection could not be established."""
