"""FastAPI semantic layer for structured ontology."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from config.settings import get_settings
from structured.data.factory import create_datasource
from structured.semantic.ontology.models import Entity, OntologySchema
from structured.semantic.ontology.registry import OntologyRegistry, get_default_registry
from structured.semantic.query_engine import QueryEngine

logger = logging.getLogger(__name__)


class AppState:
    registry: OntologyRegistry
    query_engine: QueryEngine


_state = AppState()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    registry = get_default_registry()
    registry.load_from_files(settings.ontology_definition_files)
    _state.registry = registry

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


def create_app() -> FastAPI:
    app = FastAPI(
        title="Enterprise Unified Semantic Layer",
        description="Exposes ontology metadata and a unified read API for structured data.",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.get("/ontology/entities", response_model=list[Entity], tags=["Ontology"])
    def list_entities() -> list[Entity]:
        return _state.registry.get_all_entities()

    @app.get("/ontology/entities/{name}", response_model=Entity, tags=["Ontology"])
    def get_entity(name: str) -> Entity:
        entity = _state.registry.get_entity(name)
        if entity is None:
            raise HTTPException(status_code=404, detail=f"Entity '{name}' not found")
        return entity

    @app.get("/ontology/schema", response_model=OntologySchema, tags=["Ontology"])
    def get_schema() -> OntologySchema:
        return _state.registry.schema

    @app.get("/ontology/schema/text", response_model=SchemaTextResponse, tags=["Ontology"])
    def get_schema_text() -> SchemaTextResponse:
        return SchemaTextResponse(text=_state.registry.schema.to_llm_description())

    @app.post("/query", response_model=QueryResponse, tags=["Query"])
    def execute_query(request: QueryRequest) -> QueryResponse:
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


class QueryRequest(BaseModel):
    sql: str = Field(description="SELECT SQL query to execute")
    params: Optional[dict[str, Any]] = Field(default=None)


class QueryResponse(BaseModel):
    rows: list[dict[str, Any]]
    column_names: list[str]
    row_count: int


class SchemaTextResponse(BaseModel):
    text: str


app = create_app()
