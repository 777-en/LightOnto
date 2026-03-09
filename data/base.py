from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ColumnInfo:
    name: str
    type: str
    nullable: bool = True
    primary_key: bool = False
    default: Any = None


@dataclass
class TableSchema:
    name: str
    columns: list[ColumnInfo] = field(default_factory=list)


@dataclass
class QueryResult:
    rows: list[dict[str, Any]]
    column_names: list[str]
    row_count: int


class DataSource(ABC):
    """Abstract base class for all data source implementations.

    Concrete implementations must support at least SQL-style query execution
    and schema introspection. Subclasses may translate SQL to native query
    languages when the underlying store is not SQL-based.
    """

    @abstractmethod
    def connect(self) -> None:
        """Establish connection to the underlying data store."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close connection to the underlying data store."""

    @abstractmethod
    def execute(self, query: str, params: dict[str, Any] | None = None) -> QueryResult:
        """Execute a query and return structured results.

        Args:
            query: A SQL query string (or dialect-native query for non-SQL sources).
            params: Optional named parameters for safe parameterized queries.

        Returns:
            QueryResult containing rows and metadata.
        """

    @abstractmethod
    def get_table_names(self) -> list[str]:
        """Return a list of all table (or collection) names in the data source."""

    @abstractmethod
    def get_table_schema(self, table_name: str) -> TableSchema:
        """Return column/field schema for the given table."""

    def get_full_schema(self) -> dict[str, TableSchema]:
        """Return schema for all tables. Override for efficiency if needed."""
        return {name: self.get_table_schema(name) for name in self.get_table_names()}

    def __enter__(self) -> "DataSource":
        self.connect()
        return self

    def __exit__(self, *args: Any) -> None:
        self.disconnect()
