from __future__ import annotations

import logging
from pathlib import Path

from .loader import load_ontology_from_files, load_ontology_from_yaml
from .models import Entity, OntologySchema

logger = logging.getLogger(__name__)


class OntologyRegistry:
    """In-memory registry that holds the active OntologySchema.

    Acts as a singleton-like service within the application. The semantic
    layer API and the agentic layer both obtain ontology information through
    this registry.
    """

    def __init__(self) -> None:
        self._schema: OntologySchema | None = None

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_from_file(self, path: Path | str) -> None:
        """Load (or reload) ontology from a single YAML file."""
        self._schema = load_ontology_from_yaml(path)
        logger.info(
            "OntologyRegistry: loaded %d entities from %s",
            len(self._schema.entities),
            path,
        )

    def load_from_files(self, paths: list[Path | str]) -> None:
        """Load (or reload) ontology by merging multiple YAML files."""
        self._schema = load_ontology_from_files(paths)
        logger.info(
            "OntologyRegistry: loaded %d entities from %d file(s)",
            len(self._schema.entities),
            len(paths),
        )

    def load_from_schema(self, schema: OntologySchema) -> None:
        """Directly set the ontology from a pre-built OntologySchema object."""
        self._schema = schema
        logger.info(
            "OntologyRegistry: loaded %d entities from schema object",
            len(schema.entities),
        )

    # ------------------------------------------------------------------
    # Querying
    # ------------------------------------------------------------------

    @property
    def schema(self) -> OntologySchema:
        self._ensure_loaded()
        return self._schema  # type: ignore[return-value]

    def get_all_entities(self) -> list[Entity]:
        self._ensure_loaded()
        return list(self._schema.entities)  # type: ignore[union-attr]

    def get_entity(self, name: str) -> Entity | None:
        self._ensure_loaded()
        return self._schema.get_entity(name)  # type: ignore[union-attr]

    def get_entity_by_table(self, table: str) -> Entity | None:
        self._ensure_loaded()
        return self._schema.get_entity_by_table(table)  # type: ignore[union-attr]

    def is_loaded(self) -> bool:
        return self._schema is not None

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        if self._schema is None:
            raise RuntimeError(
                "OntologyRegistry is empty. Call load_from_file() or load_from_files() first."
            )


# Module-level singleton used across the application.
_default_registry = OntologyRegistry()


def get_default_registry() -> OntologyRegistry:
    """Return the application-wide default OntologyRegistry instance."""
    return _default_registry
