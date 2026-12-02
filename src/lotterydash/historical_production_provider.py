"""Lazy, read-only historical intelligence desktop integration."""

from .historical_intelligence import IntelligenceFilter
from .historical_intelligence_details import load_snapshot
from .historical_wand_integration import install
from .persistence.repositories.historical_intelligence_repository import (
    HistoricalIntelligenceRepository,
)


class HistoricalSnapshotProvider:
    """Load an immutable snapshot through the accepted repository."""

    def __init__(self, repository_factory=None):
        self.repository_factory = (
            repository_factory
            if repository_factory is not None
            else HistoricalIntelligenceRepository
        )

        if not callable(self.repository_factory):
            raise TypeError("Repository factory must be callable")

    def __call__(self, filters):
        if not isinstance(filters, IntelligenceFilter):
            raise TypeError("Expected IntelligenceFilter")

        repository = self.repository_factory()

        return load_snapshot(repository, filters)


def install_production(window, *, repository_factory=None):
    """Install panel controls without opening a database connection."""

    existing = getattr(
        window,
        "_historical_production_integration",
        None,
    )

    if existing is not None:
        return existing

    provider = HistoricalSnapshotProvider(
        repository_factory=repository_factory
    )

    integration = install(
        window.panel_editor,
        provider,
        window,
    )

    window._historical_snapshot_provider = provider
    window._historical_production_integration = integration

    return integration
