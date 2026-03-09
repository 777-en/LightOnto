from __future__ import annotations

import logging
from pathlib import Path

import yaml

from .models import Entity, OntologySchema, Property, Relationship

logger = logging.getLogger(__name__)


def load_ontology_from_yaml(path: Path | str) -> OntologySchema:
    """Load an OntologySchema from a single YAML file.

    The YAML must conform to the structure defined in OntologySchema.
    Multiple definition files can be merged using load_ontology_from_files().
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Ontology definition file not found: {path}")

    logger.info("Loading ontology from: %s", path)
    with path.open(encoding="utf-8") as f:
        raw: dict = yaml.safe_load(f) or {}

    return _parse_schema(raw)


def load_ontology_from_files(paths: list[Path | str]) -> OntologySchema:
    """Merge multiple YAML ontology files into a single OntologySchema.

    Later files take precedence: if two files define an entity with the
    same name, the latter definition replaces the earlier one.
    """
    merged_entities: dict[str, Entity] = {}
    last_version = "1.0"
    descriptions: list[str] = []

    for p in paths:
        schema = load_ontology_from_yaml(p)
        for entity in schema.entities:
            merged_entities[entity.name] = entity
        last_version = schema.version
        if schema.description:
            descriptions.append(schema.description)

    return OntologySchema(
        entities=list(merged_entities.values()),
        version=last_version,
        description="; ".join(descriptions) if descriptions else None,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _parse_schema(raw: dict) -> OntologySchema:
    entities = [_parse_entity(e) for e in raw.get("entities", [])]
    return OntologySchema(
        entities=entities,
        version=str(raw.get("version", "1.0")),
        description=raw.get("description"),
    )


def _parse_entity(raw: dict) -> Entity:
    properties = [_parse_property(p) for p in raw.get("properties", [])]
    relationships = [_parse_relationship(r) for r in raw.get("relationships", [])]
    return Entity(
        name=raw["name"],
        description=raw.get("description"),
        table=raw["table"],
        properties=properties,
        relationships=relationships,
    )


def _parse_property(raw: dict) -> Property:
    return Property(
        name=raw["name"],
        type=raw.get("type", "string"),
        column=raw.get("column"),
        description=raw.get("description"),
        primary_key=raw.get("primary_key", False),
        nullable=raw.get("nullable", True),
        example=raw.get("example"),
    )


def _parse_relationship(raw: dict) -> Relationship:
    return Relationship(
        target=raw["target"],
        type=raw["type"],
        description=raw.get("description"),
        join_on=raw.get("join_on"),
    )
