"""Tools for structured ontology — semantic layer HTTP API."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def build_structured_tools(base_url: str, timeout: float = 30.0) -> list:
    """Construct LangChain tools that call the Semantic Layer API.

    Args:
        base_url: Root URL of the semantic layer API, e.g. "http://localhost:8000".
        timeout: HTTP request timeout in seconds.

    Returns:
        A list of LangChain Tool objects.
    """
    client = httpx.Client(base_url=base_url, timeout=timeout)

    @tool
    def get_ontology_schema() -> str:
        """获取结构化本体 schema，了解业务实体、属性、表及关系。

        在生成 SQL 之前，必须先调用此工具获取 schema。
        返回所有业务实体、属性、数据类型及实体间关系的描述。
        """
        try:
            response = client.get("/ontology/schema/text")
            response.raise_for_status()
            return response.json()["text"]
        except httpx.HTTPError as exc:
            logger.error("Failed to fetch ontology schema: %s", exc)
            return f"ERROR: Could not retrieve ontology schema — {exc}"

    @tool
    def execute_sql(sql: str, params: dict[str, Any] | None = None) -> str:
        """对结构化数据源执行只读 SQL SELECT 查询。

        Args:
            sql: 有效的 MySQL SELECT 语句。
            params: 可选，命名参数，用于安全参数化，如 {"customer_id": 42}。

        Returns:
            JSON 字符串，包含 rows、column_names、row_count。
        """
        payload: dict[str, Any] = {"sql": sql}
        if params:
            payload["params"] = params
        try:
            response = client.post("/query", json=payload)
            response.raise_for_status()
            data = response.json()
            row_count = data.get("row_count", 0)
            rows = data.get("rows", [])
            if row_count > 50:
                rows = rows[:50]
                summary = f"\n[Showing first 50 of {row_count} rows]"
            else:
                summary = ""
            return (
                json.dumps(
                    {
                        "rows": rows,
                        "column_names": data.get("column_names", []),
                        "row_count": row_count,
                    },
                    ensure_ascii=False,
                    default=str,
                )
                + summary
            )
        except httpx.HTTPStatusError as exc:
            return f"ERROR: Query failed — {exc.response.text}"
        except httpx.HTTPError as exc:
            return f"ERROR: Could not reach semantic layer — {exc}"

    return [get_ontology_schema, execute_sql]
