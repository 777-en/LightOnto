"""Unified configuration for Data Agent (structured + unstructured)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LLM
    llm_model: str = Field(default="gpt-4o", description="LLM model string (e.g. gpt-4o, claude-3-5-sonnet)")
    llm_provider: str = Field(default="openai", description="openai, anthropic, deepseek")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=4096, gt=0)

    # LLM API Keys
    openai_api_key: str = Field(default="", description="OpenAI API key")
    anthropic_api_key: str = Field(default="", description="Anthropic API key")
    deepseek_api_key: str = Field(default="", description="DeepSeek API key")

    # Unstructured (Neo4j + ES + JSON ontology)
    ontology_path: str = Field(
        default="unstructured/ontology_example.json",
        description="Path to JSON ontology for graph (node_types, relation_types)",
    )
    neo4j_uri: str = Field(default="bolt://localhost:7687", description="Neo4j connection URI")
    neo4j_user: str = Field(default="neo4j", description="Neo4j username")
    neo4j_password: str = Field(default="", description="Neo4j password")
    es_host: str = Field(default="https://localhost:9200", description="Elasticsearch host")
    es_user: str = Field(default="", description="Elasticsearch username (required for ES 8.x with security)")
    es_password: str = Field(default="", description="Elasticsearch password")
    es_verify_certs: bool = Field(default=True, description="Verify SSL certs; set False for self-signed (e.g. local ES)")
    es_index_documents: str = Field(default="document_report", description="ES index for document chunks")
    es_index_hyperedges: str = Field(default="hyperedges", description="ES index for chunk-uuid mapping")

    # Structured (MySQL 业务数据 + 可选 PostgreSQL 语义层)
    datasource_type: Literal["mysql", "postgresql"] = Field(default="mysql")
    datasource_url: str = Field(
        default="mysql+pymysql://root:password@127.0.0.1:3306/demo",
        description="SQLAlchemy 连接 URL（业务数据，如 MySQL）",
    )
    postgresql_datasource_url: str = Field(
        default="",
        description="可选。配置后启用 get_data_from_semantic_layer 工具，对 PostgreSQL 语义层执行只读查询（语义表等）",
    )
    ontology_definitions_path: str = Field(
        default="structured/definitions/example.yaml",
        description="Comma-separated paths to YAML ontology definition files",
    )
    generated_tools_path: str = Field(
        default="structured/generated_tools",
        description="Directory for persisting LLM-generated Python tools",
    )

    # Feature flags
    enable_unstructured: bool = Field(default=True, description="Enable unstructured (Neo4j/ES) tools")
    enable_structured: bool = Field(default=True, description="Enable structured (MySQL) tools")

    # Application
    app_debug: bool = False

    # Logging：控制台 + 落盘
    log_to_file: bool = Field(default=True, description="是否将日志写入文件")
    log_file: str = Field(
        default="logs/agent.log",
        description="日志文件路径（相对或绝对）",
    )
    log_file_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        description="单个日志文件最大字节数（默认 10MB），超出则轮转",
    )
    log_file_backup_count: int = Field(default=5, ge=0, description="保留的轮转日志文件个数")

    @field_validator("ontology_definitions_path")
    @classmethod
    def validate_definitions_path(cls, v: str) -> str:
        paths = [p.strip() for p in v.split(",") if p.strip()]
        if not paths:
            raise ValueError("ontology_definitions_path must not be empty")
        return v

    @property
    def ontology_definition_files(self) -> list[Path]:
        return [Path(p.strip()) for p in self.ontology_definitions_path.split(",") if p.strip()]


def get_settings() -> Settings:
    return Settings()
