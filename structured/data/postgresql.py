"""PostgreSQL data source."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .base import ColumnInfo, DataSource, QueryResult, TableSchema

logger = logging.getLogger(__name__)


class PostgreSQLDataSource(DataSource):
    """PostgreSQL data source backed by SQLAlchemy (psycopg2)."""

    def __init__(
        self,
        url: str,
        pool_size: int = 5,
        max_overflow: int = 10,
        schema: str = "public",
    ) -> None:
        self._url = url
        self._pool_size = pool_size
        self._max_overflow = max_overflow
        self._schema = schema
        self._engine: Engine | None = None

    def connect(self) -> None:
        if self._engine is not None:
            return
        # 确保使用 psycopg2 驱动（若 URL 仅为 postgresql://，则需补全）
        url = self._url
        if url.startswith("postgresql://") and "+" not in url.split("//")[0]:
            url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        elif url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+psycopg2://", 1)

        self._engine = create_engine(
            url,
            pool_size=self._pool_size,
            max_overflow=self._max_overflow,
            pool_pre_ping=True,
            echo=False,
        )
        logger.info("PostgreSQLDataSource connected: %s (schema=%s)", self._sanitized_url, self._schema)

    def disconnect(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
        logger.info("PostgreSQLDataSource disconnected")

    def execute(self, query: str, params: dict[str, Any] | None = None) -> QueryResult:
        self._ensure_connected()
        try:
            with self._engine.connect() as conn:  # type: ignore[union-attr]
                result = conn.execute(text(query), params or {})
                column_names = list(result.keys())
                rows = [dict(zip(column_names, row)) for row in result.fetchall()]
                row_count = len(rows)
                logger.debug(
                    "PostgreSQL execute ok | row_count=%d | columns=%s",
                    row_count,
                    column_names,
                )
                return QueryResult(rows=rows, column_names=column_names, row_count=row_count)
        except SQLAlchemyError as exc:
            logger.error(
                "PostgreSQL execute failed | sql_preview=%s | error=%s",
                query[:200],
                exc,
            )
            raise RuntimeError(f"Query execution error: {exc}") from exc

    def get_table_names(self) -> list[str]:
        self._ensure_connected()
        inspector = inspect(self._engine)
        return inspector.get_table_names(schema=self._schema)

    def get_table_schema(self, table_name: str) -> TableSchema:
        self._ensure_connected()
        inspector = inspect(self._engine)
        pk_constraint = inspector.get_pk_constraint(table_name, schema=self._schema)
        pk_columns: set[str] = set(pk_constraint.get("constrained_columns", []))

        columns = []
        for col in inspector.get_columns(table_name, schema=self._schema):
            columns.append(
                ColumnInfo(
                    name=col["name"],
                    type=str(col["type"]),
                    nullable=col.get("nullable", True),
                    primary_key=col["name"] in pk_columns,
                    default=col.get("default"),
                )
            )
        return TableSchema(name=table_name, columns=columns)

    def _ensure_connected(self) -> None:
        if self._engine is None:
            self.connect()

    @property
    def _sanitized_url(self) -> str:
        try:
            from sqlalchemy.engine import make_url

            u = make_url(self._url)
            return u.render_as_string(hide_password=True)
        except Exception:
            return ""
