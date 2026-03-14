"""MySQL data source."""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .base import ColumnInfo, DataSource, QueryResult, TableSchema

logger = logging.getLogger(__name__)
DEFAULT_COLLATION = "utf8mb4_unicode_ci"


def _rewrite_collation_in_join_on(sql: str, collation: str) -> str:
    out = re.sub(
        r"\bON\s+([\w.]+)\s*=\s*([\w.]+)",
        rf"ON \1 COLLATE {re.escape(collation)} = \2",
        sql,
        flags=re.IGNORECASE,
    )
    return re.sub(
        r"\bON\s+(`[^`]+`(?:\.`[^`]+`)*)\s*=\s*([\w.]+|`[^`]+`(?:\.`[^`]+`)*)",
        rf"ON \1 COLLATE {re.escape(collation)} = \2",
        out,
        flags=re.IGNORECASE,
    )


class MySQLDataSource(DataSource):
    """MySQL data source backed by SQLAlchemy."""

    def __init__(
        self,
        url: str,
        pool_size: int = 5,
        max_overflow: int = 10,
        collation: str | None = DEFAULT_COLLATION,
    ) -> None:
        self._url = url
        self._pool_size = pool_size
        self._max_overflow = max_overflow
        self._collation = collation
        self._engine: Engine | None = None

    def connect(self) -> None:
        if self._engine is not None:
            return
        connect_args: dict[str, Any] = {}
        # 始终为连接指定 utf8mb4，避免中文等字符显示为问号（除非 URL 已显式指定 charset）
        if "charset=" not in self._url.lower():
            connect_args["charset"] = "utf8mb4"

        self._engine = create_engine(
            self._url,
            pool_size=self._pool_size,
            max_overflow=self._max_overflow,
            pool_pre_ping=True,
            echo=False,
            connect_args=connect_args or None,
        )

        if self._collation:
            self._set_connection_collation()
        logger.info("MySQLDataSource connected: %s", self._sanitized_url)

    def _set_connection_collation(self) -> None:
        assert self._engine is not None
        coll = self._collation

        @event.listens_for(self._engine, "connect")
        def _on_connect(dbapi_conn: Any, connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            try:
                cursor.execute("SET NAMES utf8mb4 COLLATE %s", (coll,))
                cursor.execute("SET collation_connection = %s", (coll,))
            finally:
                cursor.close()

    def disconnect(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
        logger.info("MySQLDataSource disconnected")

    def execute(self, query: str, params: dict[str, Any] | None = None) -> QueryResult:
        self._ensure_connected()
        coll = self._collation or DEFAULT_COLLATION
        rewritten = _rewrite_collation_in_join_on(query, coll)
        if rewritten != query:
            logger.debug("mysql collation rewrite: COLLATE %s injected in JOIN ON", coll)
        query = rewritten

        try:
            with self._engine.connect() as conn:  # type: ignore[union-attr]
                result = conn.execute(text(query), params or {})
                column_names = list(result.keys())
                rows = [dict(zip(column_names, row)) for row in result.fetchall()]
                row_count = len(rows)
                logger.debug("MySQL execute ok | row_count=%d | columns=%s", row_count, column_names)
                return QueryResult(rows=rows, column_names=column_names, row_count=row_count)
        except SQLAlchemyError as exc:
            logger.error("MySQL execute failed | sql_preview=%s | error=%s", query[:200], exc)
            raise RuntimeError(f"Query execution error: {exc}") from exc

    def get_table_names(self) -> list[str]:
        self._ensure_connected()
        inspector = inspect(self._engine)
        return inspector.get_table_names()

    def get_table_schema(self, table_name: str) -> TableSchema:
        self._ensure_connected()
        inspector = inspect(self._engine)
        pk_constraint = inspector.get_pk_constraint(table_name)
        pk_columns: set[str] = set(pk_constraint.get("constrained_columns", []))

        columns = []
        for col in inspector.get_columns(table_name):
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
