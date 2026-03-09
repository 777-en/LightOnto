from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class Property(BaseModel):
    """Represents a single attribute/column of an entity."""

    name: str = Field(description="Attribute name (semantic name in ontology)")
    type: str = Field(description="Data type, e.g. integer, string, datetime, float, boolean")
    column: Optional[str] = Field(
        default=None,
        description="Table column name; when omitted, defaults to name (property name = column name)",
    )
    description: Optional[str] = Field(default=None, description="Human-readable semantic description")
    primary_key: bool = Field(default=False, description="Whether this attribute is the primary key")
    nullable: bool = Field(default=True)
    example: Optional[Any] = Field(default=None, description="Representative example value")

    def resolve_column(self) -> str:
        """Return the actual table column name (column if set, else name)."""
        return self.column if self.column is not None else self.name


class Relationship(BaseModel):
    """Describes a semantic relationship between two entities."""

    target: str = Field(description="Name of the target entity")
    type: Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"] = Field(
        description="Cardinality of the relationship"
    )
    description: Optional[str] = Field(default=None)
    join_on: Optional[str] = Field(
        default=None,
        description="SQL JOIN condition, e.g. 'orders.customer_id = customers.id'",
    )


class Entity(BaseModel):
    """Represents a business entity modeled in the ontology.

    Each entity typically maps to one database table but may aggregate
    multiple tables through a primary table plus join annotations.
    """

    name: str = Field(description="Business entity name, e.g. 'Order', 'Customer'")
    description: Optional[str] = Field(default=None, description="Business-level semantic description")
    table: str = Field(description="Primary database table name this entity maps to")
    properties: list[Property] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)

    def get_property(self, name: str) -> Optional[Property]:
        return next((p for p in self.properties if p.name == name), None)

    def primary_key_property(self) -> Optional[Property]:
        return next((p for p in self.properties if p.primary_key), None)

    def to_llm_description(self) -> str:
        """Produce a compact text description suitable for inclusion in LLM prompts."""
        lines: list[str] = [
            f"Entity: {self.name}",
            f"  Table: {self.table}",
        ]
        if self.description:
            lines.append(f"  Description: {self.description}")

        lines.append("  Properties:")
        for prop in self.properties:
            pk_marker = " [PK]" if prop.primary_key else ""
            nullable_marker = "" if prop.nullable else " [NOT NULL]"
            col = prop.resolve_column()
            col_hint = f" → column: {col}" if col != prop.name else ""
            desc = f" — {prop.description}" if prop.description else ""
            lines.append(f"    - {prop.name}{col_hint}: {prop.type}{pk_marker}{nullable_marker}{desc}")

        if self.relationships:
            lines.append("  Relationships:")
            for rel in self.relationships:
                join = f" (JOIN: {rel.join_on})" if rel.join_on else ""
                desc = f" — {rel.description}" if rel.description else ""
                lines.append(f"    - {self.name} --[{rel.type}]--> {rel.target}{join}{desc}")

        return "\n".join(lines)


class OntologySchema(BaseModel):
    """Top-level container for the complete enterprise ontology."""

    entities: list[Entity] = Field(default_factory=list)
    version: str = Field(default="1.0")
    description: Optional[str] = Field(default=None)

    def get_entity(self, name: str) -> Optional[Entity]:
        return next((e for e in self.entities if e.name == name), None)

    def get_entity_by_table(self, table: str) -> Optional[Entity]:
        return next((e for e in self.entities if e.table == table), None)

    def to_llm_description(self) -> str:
        """Produce the full ontology schema as structured text for LLM prompts."""
        sections = [f"# Enterprise Ontology Schema (v{self.version})"]
        if self.description:
            sections.append(f"# {self.description}")
        sections.append("")
        for entity in self.entities:
            sections.append(entity.to_llm_description())
            sections.append("")
        return "\n".join(sections).strip()
