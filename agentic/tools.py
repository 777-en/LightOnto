from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def build_semantic_tools(base_url: str, timeout: float = 30.0):
    """Construct LangChain tools that call the Semantic Layer API.

    This factory is called at agent initialisation time so that the
    base_url can be injected without relying on global state.

    Args:
        base_url: Root URL of the semantic layer API, e.g. "http://localhost:8000".
        timeout: HTTP request timeout in seconds.

    Returns:
        A list of LangChain Tool objects ready to bind to an LLM.
    """
    client = httpx.Client(base_url=base_url, timeout=timeout)

    @tool
    def get_ontology_schema() -> str:
        """Retrieve the complete enterprise ontology schema as structured text.

        Returns a description of all business entities, their attributes, data types,
        and inter-entity relationships. Always call this first before generating SQL.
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
        """Execute a read-only SQL SELECT query against the enterprise data source.

        Args:
            sql: A valid MySQL SELECT statement.
            params: Optional dict of named parameters for safe parameterisation,
                    e.g. {"customer_id": 42}.

        Returns:
            JSON string with keys: rows (list of dicts), column_names, row_count.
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
            # Limit output size for large result sets
            if row_count > 50:
                rows = rows[:50]
                summary = f"\n[Showing first 50 of {row_count} rows]"
            else:
                summary = ""
            return json.dumps({"rows": rows, "column_names": data.get("column_names", []), "row_count": row_count}, ensure_ascii=False, default=str) + summary
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text
            logger.error("SQL execution failed (%s): %s", exc.response.status_code, detail)
            return f"ERROR: Query failed — {detail}"
        except httpx.HTTPError as exc:
            logger.error("HTTP error during SQL execution: %s", exc)
            return f"ERROR: Could not reach semantic layer — {exc}"

    return [get_ontology_schema, execute_sql]
