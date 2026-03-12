"""Unified ontology info tool — structured and unstructured."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from langchain_core.tools import tool

from config.settings import get_settings


def _load_unstructured_ontology() -> dict:
    """Load ontology from JSON file (unstructured)."""
    settings = get_settings()
    path = Path(settings.ontology_path)
    if not path.exists():
        return {"error": f"Ontology file not found: {path}"}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _query_unstructured(
    ont: dict,
    query_type: str,
    node_type: Optional[str],
    relation_type: Optional[str],
) -> dict:
    """Apply query filters to unstructured ontology."""
    result = {}

    if query_type == "all" or query_type == "node_types":
        node_types = ont.get("node_types", [])
        if node_type:
            for nt in node_types:
                if nt.get("type_def") == node_type:
                    result["node_type_detail"] = nt
                    break
            if "node_type_detail" not in result:
                result["error"] = f"Node type '{node_type}' not found"
        else:
            result["node_types"] = node_types

    if query_type == "all" or query_type == "relation_types":
        if "error" not in result:
            relation_types = ont.get("relation_types", [])
            if relation_type:
                for rt in relation_types:
                    if rt.get("type_def") == relation_type:
                        result["relation_type_detail"] = rt
                        break
                if "relation_type_detail" not in result:
                    result["error"] = result.get("error", "") or f"Relation type '{relation_type}' not found"
            else:
                result["relation_types"] = relation_types

    return result


def _get_structured_schema() -> str:
    """Get structured ontology schema from registry."""
    from structured.semantic.ontology.registry import get_default_registry

    registry = get_default_registry()
    if not registry.is_loaded():
        settings = get_settings()
        registry.load_from_files(settings.ontology_definition_files)
    return registry.schema.to_llm_description()


@tool
def get_ontology_info(
    info_type: Literal["structured", "unstructured"] = "unstructured",
    query_type: str = "all",
    node_type: Optional[str] = None,
    relation_type: Optional[str] = None,
) -> str:
    """获取本体信息。通过 info_type 控制返回结构化或非结构化 schema。

    Args:
        info_type: "structured" 返回业务实体/表/关系（SQL 用）；"unstructured" 返回节点类型、关系类型（Cypher 用）
        query_type: 仅当 info_type="unstructured" 时有效。可选: "all"(全部)、"node_types"(仅节点类型)、"relation_types"(仅关系类型)
        node_type: 仅当 info_type="unstructured" 时有效，指定节点类型获取详情
        relation_type: 仅当 info_type="unstructured" 时有效，指定关系类型获取详情

    Returns:
        本体定义的 JSON 或文本描述
    """
    if info_type == "structured":
        return _get_structured_schema()

    ont = _load_unstructured_ontology()
    if "error" in ont:
        return json.dumps(ont, ensure_ascii=False, indent=2)

    result = _query_unstructured(ont, query_type, node_type, relation_type)
    return json.dumps(result, ensure_ascii=False, indent=2)
