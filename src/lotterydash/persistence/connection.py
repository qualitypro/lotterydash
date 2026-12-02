"""PostgreSQL connection and transaction management."""

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .config import DatabaseConfig
from .exceptions import DatabaseConnectionError


class Database:
    def __init__(self, config=None):
        self.config = (
            config or DatabaseConfig.from_environment()
        )

    def connect(self):
        try:
            return psycopg.connect(
                **self.config.connection_parameters(),
                row_factory=dict_row,
            )
        except psycopg.OperationalError as exc:
            raise DatabaseConnectionError(
                "Unable to connect to LotteryDash PostgreSQL."
            ) from exc

    @contextmanager
    def transaction(self):
        with self.connect() as connection:
            yield connection

    def health_check(self):
        with self.transaction() as connection:
            return connection.execute(
                """
                SELECT
                    current_database() AS database,
                    current_user AS username,
                    current_setting(
                        'server_version'
                    ) AS server_version,
                    current_setting(
                        'TimeZone'
                    ) AS timezone,
                    inet_server_addr()::text AS host,
                    inet_server_port() AS port
                """
            ).fetchone()
