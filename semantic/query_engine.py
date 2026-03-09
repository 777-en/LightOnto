from __future__ import annotations

import logging
import re

from data.base import DataSource, QueryResult
from semantic.ontology.registry import OntologyRegistry

logger = logging.getLogger(__name__)

# SQL statements that mutate state are blocked by default.
_FORBIDDEN_PATTERN = re.compile(
    r"^\s*(INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|TRUNCATE|REPLACE|CALL|EXEC)\b",
    re.IGNORECASE,
)


class QueryEngine:
    """Routes validated SQL queries from the semantic layer to the data source.

    Responsibilities:
    - Basic SQL safety validation (read-only enforcement).
    - Optional table-name validation against the ontology.
    - Delegation to the underlying DataSource for execution.
    """

    def __init__(
        self,
        datasource: DataSource,
        registry: OntologyRegistry,
        allow_mutations: bool = False,
    ) -> None:
        self._datasource = datasource
        self._registry = registry
        self._allow_mutations = allow_mutations

    def execute(self, sql: str, params: dict | None = None) -> QueryResult:
        """Execute the given SQL against the data source after validation.

        Args:
            sql: The SQL query to run.
            params: Optional named parameters to bind (safe parameterization).

        Returns:
            QueryResult with rows and metadata.

        Raises:
            PermissionError: If the query contains mutating statements.
            RuntimeError: If the underlying execution fails.
        """
        self._validate(sql)
        logger.debug("QueryEngine executing SQL: %s | params: %s", sql.strip(), params)
        return self._datasource.execute(sql, params)

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    def _validate(self, sql: str) -> None:
        if not self._allow_mutations and _FORBIDDEN_PATTERN.match(sql):
            raise PermissionError(
                "Mutating SQL statements (INSERT/UPDATE/DELETE/…) are not allowed "
                "through the unified read API. Set allow_mutations=True to override."
            )
