from __future__ import annotations

from typing import Literal

from .base import DataSource


def create_datasource(
    datasource_type: Literal["mysql", "postgresql"],
    url: str,
    **kwargs: object,
) -> DataSource:
    """Factory function that instantiates the appropriate DataSource implementation.

    Args:
        datasource_type: The type of data source ("mysql", "postgresql", …).
        url: SQLAlchemy connection URL.
        **kwargs: Additional keyword arguments forwarded to the implementation.

    Returns:
        A concrete DataSource instance (not yet connected).

    Raises:
        ValueError: If the requested datasource_type is not supported.
    """
    if datasource_type == "mysql":
        from .mysql import MySQLDataSource

        return MySQLDataSource(url=url, **kwargs)  # type: ignore[arg-type]

    if datasource_type == "postgresql":
        # Placeholder — import when the implementation is added.
        raise NotImplementedError(
            "PostgreSQL datasource is not yet implemented. "
            "Add data/postgresql.py and wire it here."
        )

    raise ValueError(
        f"Unsupported datasource_type: '{datasource_type}'. "
        f"Supported types: mysql, postgresql."
    )
