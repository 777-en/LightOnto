from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .base import ColumnInfo, DataSource, QueryResult, TableSchema

logger = logging.getLogger(__name__)

# 统一连接排序规则，避免不同表/列混用 utf8mb4_general_ci 与 utf8mb4_0900_ai_ci 导致 1267 错误
DEFAULT_COLLATION = "utf8mb4_unicode_ci"

# #region agent log
_DEBUG_LOG_PATH = "/Users/hch/Documents/project/demo260309/.cursor/debug-2a9294.log"
def _debug_log(location: str, message: str, data: dict, hypothesis_id: str) -> None:
    try:
        import os
        _dir = os.path.dirname(_DEBUG_LOG_PATH)
        if _dir and not os.path.isdir(_dir):
            os.makedirs(_dir, exist_ok=True)
        with open(_DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps({"sessionId": "2a9294", "id": f"log_{int(time.time()*1000)}", "timestamp": int(time.time() * 1000), "location": location, "message": message, "data": data, "hypothesisId": hypothesis_id}, ensure_ascii=False) + "\n")
    except Exception:
        pass
# #endregion


def _rewrite_collation_in_join_on(sql: str, collation: str) -> str:
    """在 JOIN ON 的等号左侧注入 COLLATE，避免两列排序规则不一致导致 1267。"""
    # 匹配 ON left = right（支持 a.b 或 `a`.`b` 形式）
    out = re.sub(
        r"\bON\s+([\w.]+)\s*=\s*([\w.]+)",
        rf"ON \1 COLLATE {re.escape(collation)} = \2",
        sql,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\bON\s+(`[^`]+`(?:\.`[^`]+`)*)\s*=\s*([\w.]+|`[^`]+`(?:\.`[^`]+`)*)",
        rf"ON \1 COLLATE {re.escape(collation)} = \2",
        out,
        flags=re.IGNORECASE,
    )
    return out


class MySQLDataSource(DataSource):
    """MySQL data source backed by SQLAlchemy.

    Supports MySQL 5.7+ and MariaDB 10.3+. The connection URL must follow
    SQLAlchemy format: mysql+pymysql://user:password@host:port/database

    Connection collation is set to utf8mb4_unicode_ci so that string comparisons
    work consistently when tables use different collations (e.g. utf8mb4_general_ci
    vs utf8mb4_0900_ai_ci).
    """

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
        # 确保连接使用 utf8mb4，便于与 collation 一致
        connect_args: dict[str, Any] = {}
        if "charset" not in self._url and "?" not in self._url.split("/")[-1]:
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
        """为每个新连接设置统一的 charset/collation，减轻 1267 混用排序规则错误。

        注意：若 SQL 中比较的是来自不同表的列（如 JOIN），且这些列在库表定义中
        使用了不同 collation，仅设置连接仍可能报 1267。此时需在库表层面统一排序规则，
        见 scripts/fix_mysql_collation.sql 或 README。
        """
        assert self._engine is not None
        coll = self._collation

        @event.listens_for(self._engine, "connect")
        def _on_connect(dbapi_conn: Any, connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            try:
                # 统一连接的字符集与排序规则（字面量、连接默认比较）
                cursor.execute("SET NAMES utf8mb4 COLLATE %s", (coll,))
                cursor.execute("SET collation_connection = %s", (coll,))
                # #region agent log
                _debug_log("mysql.py:_on_connect", "connect event ran, collation set", {"collation": coll}, "H2")
                # #endregion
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
            logger.info("mysql collation rewrite: COLLATE %s injected in JOIN ON", coll)
            # #region agent log
            _debug_log("mysql.py:execute", "post-fix: COLLATE injected in JOIN ON", {"sql_preview": rewritten[:350]}, "post-fix")
            # #endregion
        query = rewritten

        sql_preview = query.strip()[:500] + ("..." if len(query.strip()) > 500 else "")
        logger.info("MySQL execute start | sql_preview=%s | params=%s", sql_preview, params)
        start = time.perf_counter()

        try:
            with self._engine.connect() as conn:  # type: ignore[union-attr]
                # #region agent log
                try:
                    r = conn.execute(text("SELECT @@collation_connection AS c"))
                    row = r.fetchone()
                    _debug_log("mysql.py:execute", "before query", {"@@collation_connection": row[0] if row else None, "sql_preview": query[:350]}, "H1")
                except Exception:
                    pass
                # #endregion
                result = conn.execute(text(query), params or {})
                column_names = list(result.keys())
                rows = [dict(zip(column_names, row)) for row in result.fetchall()]
                elapsed = time.perf_counter() - start
                row_count = len(rows)
                logger.info(
                    "MySQL execute ok | row_count=%d | columns=%s | elapsed_sec=%.3f",
                    row_count,
                    column_names,
                    elapsed,
                )
                if logger.isEnabledFor(logging.DEBUG) and row_count > 0:
                    logger.debug("MySQL result sample (first row): %s", rows[0] if rows else None)
                return QueryResult(
                    rows=rows,
                    column_names=column_names,
                    row_count=row_count,
                )
        except SQLAlchemyError as exc:
            elapsed = time.perf_counter() - start
            # #region agent log
            if "1267" in str(exc) or "Illegal mix of collations" in str(exc):
                _debug_log("mysql.py:execute", "1267 collation error", {"error_snippet": str(exc)[:500], "sql_preview": query[:350]}, "H1")
            # #endregion
            logger.error(
                "MySQL execute failed | elapsed_sec=%.3f | sql_preview=%s | error=%s",
                elapsed,
                sql_preview,
                exc,
            )
            raise RuntimeError(f"Query execution error: {exc}") from exc

    def get_table_names(self) -> list[str]:
        self._ensure_connected()
        inspector = inspect(self._engine)
        names = inspector.get_table_names()
        logger.debug("MySQL get_table_names | count=%d | tables=%s", len(names), names)
        return names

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
        logger.debug(
            "MySQL get_table_schema | table=%s | columns=%d | pk=%s",
            table_name,
            len(columns),
            [c.name for c in columns if c.primary_key],
        )
        return TableSchema(name=table_name, columns=columns)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _ensure_connected(self) -> None:
        if self._engine is None:
            self.connect()

    @property
    def _sanitized_url(self) -> str:
        """Return URL with password masked for logging."""
        try:
            from sqlalchemy.engine import make_url

            u = make_url(self._url)
            return u.render_as_string(hide_password=True)
        except Exception:
            return "<url>"
