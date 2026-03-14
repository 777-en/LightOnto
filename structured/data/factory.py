"""DataSource factory."""
from __future__ import annotations

from typing import Literal

from .base import DataSource


def create_datasource(
    datasource_type: Literal["mysql", "postgresql"],
    url: str,
    **kwargs: object,
) -> DataSource:
    if datasource_type == "mysql":
        from .mysql import MySQLDataSource
        return MySQLDataSource(url=url, **kwargs)  # type: ignore[arg-type]

    if datasource_type == "postgresql":
        from .postgresql import PostgreSQLDataSource
        return PostgreSQLDataSource(url=url, **kwargs)  # type: ignore[arg-type]

    raise ValueError(
        f"Unsupported datasource_type: '{datasource_type}'. "
        "Supported types: mysql, postgresql."
    )
