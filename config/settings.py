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
    llm_model: str = Field(default="openai/gpt-4o", description="litellm model string")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_max_tokens: int = Field(default=4096, gt=0)

    # Data source
    datasource_type: Literal["mysql", "postgresql"] = Field(default="mysql")
    datasource_url: str = Field(
        default="mysql+pymysql://root:password@127.0.0.1:3306/demo",
        description="SQLAlchemy connection URL",
    )

    # Ontology
    ontology_definitions_path: str = Field(
        default="definitions/example.yaml",
        description="Comma-separated paths to YAML ontology definition files",
    )

    # Application
    app_debug: bool = False
    app_host: str = "0.0.0.0"
    app_port: int = 8000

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
