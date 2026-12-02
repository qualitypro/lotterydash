"""Transactional historical source and game mapping registry."""

from ..connection import Database
from ..provenance_models import (
    DataSource,
    DataSourceDefinition,
    FrozenJSON,
    GameDataSource,
    GameDataSourceDefinition,
    ProvenanceValidationError,
    SourceType,
    boolean,
    nonblank,
    positive_id,
    require,
)


class ProvenanceRegistryError(RuntimeError):
    """Base source registry error."""


class ProvenanceRegistryNotFound(ProvenanceRegistryError):
    """Requested registry record does not exist."""


class ProvenanceRegistryConflict(ProvenanceRegistryError):
    """Existing identity has a different definition."""


class PostgresProvenanceRegistry:

    def __init__(self, database=None):
        self._database = (
            Database() if database is None else database
        )

    @staticmethod
    def _lock(connection):
        connection.execute(
            "SELECT lottery.lock_historical_write()"
        )

    @staticmethod
    def _source(row):
        return DataSource(
            source_id=row["id"],
            definition=DataSourceDefinition(
                code=row["code"],
                name=row["name"],
                source_type=SourceType(row["source_type"]),
                website_url=row["website_url"],
                attribution=row["attribution"],
                is_active=row["is_active"],
                configuration=FrozenJSON(
                    row["configuration_text"]
                ),
            ),
            created_at=row["created_at"],
        )

    @staticmethod
    def _mapping(row):
        return GameDataSource(
            game_data_source_id=row["id"],
            definition=GameDataSourceDefinition(
                game_id=row["game_id"],
                source_id=row["source_id"],
                external_game_code=row["external_game_code"],
                endpoint_url=row["endpoint_url"],
                is_enabled=row["is_enabled"],
                capabilities=FrozenJSON(
                    row["capabilities_text"]
                ),
            ),
        )

    @staticmethod
    def _source_sql():
        return """
            SELECT *,
                   configuration::text AS configuration_text
            FROM ingestion.data_sources
        """

    @staticmethod
    def _mapping_sql():
        return """
            SELECT *,
                   capabilities::text AS capabilities_text
            FROM ingestion.game_data_sources
        """

    def _find_source(self, connection, code):
        row = connection.execute(
            self._source_sql() + " WHERE code = %s",
            (code,),
        ).fetchone()

        return None if row is None else self._source(row)

    def _get_source(self, connection, source_id):
        row = connection.execute(
            self._source_sql() + " WHERE id = %s",
            (source_id,),
        ).fetchone()

        if row is None:
            raise ProvenanceRegistryNotFound(
                f"Source {source_id} not found"
            )

        return self._source(row)

    def _get_mapping(self, connection, mapping_id):
        row = connection.execute(
            self._mapping_sql() + " WHERE id = %s",
            (mapping_id,),
        ).fetchone()

        if row is None:
            raise ProvenanceRegistryNotFound(
                f"Game source mapping {mapping_id} not found"
            )

        return self._mapping(row)

    @staticmethod
    def _require_game(connection, game_id):
        row = connection.execute(
            "SELECT id FROM lottery.games WHERE id = %s",
            (game_id,),
        ).fetchone()

        if row is None:
            raise ProvenanceRegistryNotFound(
                f"Game {game_id} not found"
            )

    def ensure_source(self, definition):
        require(
            isinstance(definition, DataSourceDefinition),
            "DataSourceDefinition required",
        )

        with self._database.transaction() as connection:

            self._lock(connection)

            existing = self._find_source(
                connection,
                definition.code,
            )

            if existing is not None:

                if existing.definition != definition:
                    raise ProvenanceRegistryConflict(
                        f"Conflicting source: {definition.code}"
                    )

                return existing

            row = connection.execute(
                """
                INSERT INTO ingestion.data_sources (
                    code, name, source_type,
                    website_url, attribution,
                    is_active, configuration
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)
                RETURNING id
                """,
                (
                    definition.code,
                    definition.name,
                    definition.source_type.value,
                    definition.website_url,
                    definition.attribution,
                    definition.is_active,
                    definition.configuration.encoded,
                ),
            ).fetchone()

            result = self._get_source(
                connection,
                row["id"],
            )

            if result.definition != definition:
                raise ProvenanceRegistryError(
                    "Source definition round trip changed"
                )

            return result

    def get_source(self, source_id):
        positive_id(source_id, "source_id")

        with self._database.transaction() as connection:
            return self._get_source(connection, source_id)

    def find_source(self, code):
        nonblank(code, "code")

        with self._database.transaction() as connection:
            return self._find_source(connection, code)

    def list_sources(self, *, include_inactive=False):
        boolean(include_inactive, "include_inactive")

        statement = self._source_sql()

        if not include_inactive:
            statement += " WHERE is_active"

        statement += ' ORDER BY code COLLATE "C", id'

        with self._database.transaction() as connection:
            return tuple(
                self._source(row)
                for row in connection.execute(
                    statement
                ).fetchall()
            )

    def ensure_game_source(self, definition):
        require(
            isinstance(
                definition,
                GameDataSourceDefinition,
            ),
            "GameDataSourceDefinition required",
        )

        with self._database.transaction() as connection:

            self._lock(connection)

            self._require_game(
                connection,
                definition.game_id,
            )

            source = self._get_source(
                connection,
                definition.source_id,
            )

            if definition.is_enabled:
                require(
                    source.definition.is_active,
                    "Inactive source cannot have an enabled mapping",
                )

            row = connection.execute(
                self._mapping_sql() + """
                WHERE game_id = %s AND source_id = %s
                """,
                (
                    definition.game_id,
                    definition.source_id,
                ),
            ).fetchone()

            if row is not None:
                existing = self._mapping(row)

                if existing.definition != definition:
                    raise ProvenanceRegistryConflict(
                        "Conflicting game source definition"
                    )

                return existing

            row = connection.execute(
                """
                SELECT id
                FROM ingestion.game_data_sources
                WHERE source_id = %s
                  AND external_game_code = %s
                """,
                (
                    definition.source_id,
                    definition.external_game_code,
                ),
            ).fetchone()

            if row is not None:
                raise ProvenanceRegistryConflict(
                    "External game code already mapped"
                )

            row = connection.execute(
                """
                INSERT INTO ingestion.game_data_sources (
                    game_id, source_id, external_game_code,
                    endpoint_url, is_enabled, capabilities
                )
                VALUES (%s,%s,%s,%s,%s,%s::jsonb)
                RETURNING id
                """,
                (
                    definition.game_id,
                    definition.source_id,
                    definition.external_game_code,
                    definition.endpoint_url,
                    definition.is_enabled,
                    definition.capabilities.encoded,
                ),
            ).fetchone()

            result = self._get_mapping(
                connection,
                row["id"],
            )

            if result.definition != definition:
                raise ProvenanceRegistryError(
                    "Game source definition round trip changed"
                )

            return result

    def get_game_source(self, game_data_source_id):
        positive_id(
            game_data_source_id,
            "game_data_source_id",
        )

        with self._database.transaction() as connection:
            return self._get_mapping(
                connection,
                game_data_source_id,
            )

    def list_game_sources(self, game_id, *, enabled_only=False):
        positive_id(game_id, "game_id")
        boolean(enabled_only, "enabled_only")

        statement = self._mapping_sql() + " WHERE game_id = %s"

        if enabled_only:
            statement += " AND is_enabled"

        statement += " ORDER BY source_id, id"

        with self._database.transaction() as connection:

            self._require_game(connection, game_id)

            return tuple(
                self._mapping(row)
                for row in connection.execute(
                    statement,
                    (game_id,),
                ).fetchall()
            )
