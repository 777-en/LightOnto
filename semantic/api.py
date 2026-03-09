from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from config.settings import get_settings
from data.factory import create_datasource
from semantic.ontology.models import Entity, OntologySchema
from semantic.ontology.registry import OntologyRegistry, get_default_registry
from semantic.query_engine import QueryEngine

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Application state container
# ---------------------------------------------------------------------------


class AppState:
    registry: OntologyRegistry
    query_engine: QueryEngine


_state = AppState()


# ---------------------------------------------------------------------------
# Lifespan: initialise registry and query engine on startup
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    # Load ontology
    registry = get_default_registry()
    registry.load_from_files(settings.ontology_definition_files)
    _state.registry = registry

    # Build data source and query engine
    datasource = create_datasource(
        datasource_type=settings.datasource_type,
        url=settings.datasource_url,
    )
    datasource.connect()
    _state.query_engine = QueryEngine(datasource=datasource, registry=registry)
    logger.info("Semantic layer initialised")

    yield

    datasource.disconnect()
    logger.info("Semantic layer shut down")


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enterprise Unified Semantic Layer",
        description=(
            "Exposes ontology metadata and a unified read API for LLM agents "
            "to query enterprise structured data."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    # ------------------------------------------------------------------
    # Ontology endpoints
    # ------------------------------------------------------------------

    @app.get(
        "/ontology/entities",
        response_model=list[Entity],
        summary="List all ontology entities",
        tags=["Ontology"],
    )
    def list_entities() -> list[Entity]:
        """Return metadata for every entity defined in the active ontology."""
        return _state.registry.get_all_entities()

    @app.get(
        "/ontology/entities/{name}",
        response_model=Entity,
        summary="Get a single entity by name",
        tags=["Ontology"],
    )
    def get_entity(name: str) -> Entity:
        entity = _state.registry.get_entity(name)
        if entity is None:
            raise HTTPException(status_code=404, detail=f"Entity '{name}' not found")
        return entity

    @app.get(
        "/ontology/schema",
        response_model=OntologySchema,
        summary="Get the full ontology schema (structured)",
        tags=["Ontology"],
    )
    def get_schema() -> OntologySchema:
        """Return the complete ontology schema as a structured object."""
        return _state.registry.schema

    @app.get(
        "/ontology/schema/text",
        response_model=SchemaTextResponse,
        summary="Get the full ontology schema as LLM-ready text",
        tags=["Ontology"],
    )
    def get_schema_text() -> SchemaTextResponse:
        """Return the ontology as a human-readable text block for LLM prompt injection."""
        return SchemaTextResponse(text=_state.registry.schema.to_llm_description())

    # ------------------------------------------------------------------
    # Unified read API
    # ------------------------------------------------------------------

    @app.post(
        "/query",
        response_model=QueryResponse,
        summary="Execute a read-only SQL query against the data source",
        tags=["Query"],
    )
    def execute_query(request: QueryRequest) -> QueryResponse:
        """Execute the provided SQL and return rows.

        The query engine validates that only SELECT statements are allowed.
        Named parameters can be passed via `params` for safe parameterisation.
        """
        try:
            result = _state.query_engine.execute(request.sql, request.params)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc))

        return QueryResponse(
            rows=result.rows,
            column_names=result.column_names,
            row_count=result.row_count,
        )

    return app


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------


class QueryRequest(BaseModel):
    sql: str = Field(description="SELECT SQL query to execute")
    params: Optional[dict[str, Any]] = Field(
        default=None,
        description="Named parameters for parameterised queries, e.g. {'id': 42}",
    )


class QueryResponse(BaseModel):
    rows: list[dict[str, Any]]
    column_names: list[str]
    row_count: int


class SchemaTextResponse(BaseModel):
    text: str


# Module-level app instance used by uvicorn.
app = create_app()
