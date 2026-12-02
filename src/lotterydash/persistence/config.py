"""Database connection configuration."""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DatabaseConfig:
    host: str = "127.0.0.1"
    port: int = 5432
    database: str = "lotterydash"
    username: str = "lotterydash"
    password: str | None = field(
        default=None,
        repr=False,
    )
    connect_timeout: int = 5

    @classmethod
    def from_environment(cls):
        return cls(
            host=os.getenv(
                "LOTTERYDASH_DB_HOST", "127.0.0.1"
            ),
            port=int(os.getenv(
                "LOTTERYDASH_DB_PORT", "5432"
            )),
            database=os.getenv(
                "LOTTERYDASH_DB_NAME", "lotterydash"
            ),
            username=os.getenv(
                "LOTTERYDASH_DB_USER", "lotterydash"
            ),
            password=os.getenv(
                "LOTTERYDASH_DB_PASSWORD"
            ),
        )

    def connection_parameters(self):
        parameters = {
            "host": self.host,
            "port": self.port,
            "dbname": self.database,
            "user": self.username,
            "connect_timeout": self.connect_timeout,
            "application_name": "LotteryDash",
            "options": "-c timezone=UTC",
        }

        if self.password is not None:
            parameters["password"] = self.password

        return parameters
