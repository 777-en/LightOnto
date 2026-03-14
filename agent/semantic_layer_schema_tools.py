"""Agent 可调用的工具：返回 create_semantic_layer.sql 中每个表的 schema。"""
from __future__ import annotations

import json
from typing import Literal

from langchain_core.tools import StructuredTool, tool

# ---------------------------------------------------------------------------
# 从 create_semantic_layer.sql 提取的 schema 定义（点表 + 边表）
# ---------------------------------------------------------------------------

SEMANTIC_LAYER_SCHEMAS: dict[str, list[dict]] = {
    "semantic_term": [
        {"name": "term_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "name", "type": "VARCHAR(255)", "nullable": False, "unique": True, "comment": "术语名"},
        {"name": "domain", "type": "VARCHAR(100)", "nullable": True, "comment": "领域"},
        {"name": "synonyms", "type": "TEXT[]", "nullable": True, "comment": "同义词数组"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'", "comment": "状态"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "physical_entity": [
        {"name": "entity_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "entity_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('PhysicalTable', 'VirtualView')", "comment": "实体类型"},
        {"name": "database_name", "type": "VARCHAR(100)", "nullable": True, "comment": "数据库名"},
        {"name": "schema_name", "type": "VARCHAR(100)", "nullable": True, "comment": "模式名"},
        {"name": "table_name", "type": "VARCHAR(100)", "nullable": False, "comment": "表名"},
        {"name": "layer", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('ODS', 'DWD', 'DWS', 'ADS')", "comment": "分层"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(database_name, schema_name, table_name)"},
    ],
    "semantic_dimension": [
        {"name": "dimension_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "name", "type": "VARCHAR(255)", "nullable": False, "comment": "维度名"},
        {"name": "physical_column", "type": "VARCHAR(100)", "nullable": False, "comment": "物理列名"},
        {"name": "data_type", "type": "VARCHAR(50)", "nullable": False, "comment": "数据类型"},
        {"name": "is_primary_key", "type": "BOOLEAN", "nullable": True, "default": "FALSE", "comment": "是否主键"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "semantic_metric": [
        {"name": "metric_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "name", "type": "VARCHAR(255)", "nullable": False, "unique": True, "comment": "指标名"},
        {"name": "calculation_formula", "type": "TEXT", "nullable": True, "comment": "计算公式"},
        {"name": "sql_snippet", "type": "TEXT", "nullable": False, "comment": "SQL 片段"},
        {"name": "unit", "type": "VARCHAR(50)", "nullable": True, "comment": "单位"},
        {"name": "supported_grains", "type": "TEXT[]", "nullable": True, "comment": "支持粒度"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "knowledge_evidence": [
        {"name": "evidence_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "name", "type": "VARCHAR(255)", "nullable": False, "comment": "证据标题"},
        {"name": "evidence_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Golden_SQL', 'Meeting_Note', 'Wiki_Rule')", "comment": "证据类型"},
        {"name": "raw_text", "type": "TEXT", "nullable": False, "comment": "原始文本语料"},
        {"name": "confidence_score", "type": "INT", "nullable": True, "check": "BETWEEN 0 AND 100", "comment": "置信度"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "chunk_index", "type": "INT", "nullable": True, "default": "0", "comment": "切片序号"},
        {"name": "embedding", "type": "vector(1536)", "nullable": True, "comment": "向量"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "governance_policy": [
        {"name": "policy_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "name", "type": "VARCHAR(255)", "nullable": False, "comment": "策略名"},
        {"name": "policy_level", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Row', 'Column', 'Table')", "comment": "策略层级"},
        {"name": "enforcement_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Masking', 'Filtering', 'Block')", "comment": "执行类型"},
        {"name": "rule_definition", "type": "TEXT", "nullable": False, "comment": "规则定义"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "agent_action": [
        {"name": "action_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "name", "type": "VARCHAR(255)", "nullable": False, "unique": True, "comment": "动作名"},
        {"name": "execution_mode", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Sync', 'Async', 'DryRun')", "comment": "执行模式"},
        {"name": "endpoint", "type": "VARCHAR(255)", "nullable": False, "comment": "端点"},
        {"name": "parameters_schema", "type": "JSON", "nullable": False, "comment": "参数 schema"},
        {"name": "llm_context", "type": "TEXT", "nullable": False, "comment": "LLM 上下文"},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "updated_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
    ],
    "edge_has_join": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_entity_id", "type": "UUID", "nullable": False, "comment": "源 physical_entity.entity_id", "fk": "physical_entity(entity_id)"},
        {"name": "target_entity_id", "type": "UUID", "nullable": False, "comment": "目标 physical_entity.entity_id", "fk": "physical_entity(entity_id)"},
        {"name": "join_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('LEFT JOIN', 'INNER JOIN', 'FULL OUTER JOIN')"},
        {"name": "join_condition", "type": "TEXT", "nullable": False, "comment": "JOIN 条件"},
        {"name": "cardinality", "type": "VARCHAR(20)", "nullable": True, "check": "IN ('1:1', '1:N', 'N:1', 'N:M')"},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_entity_id, target_entity_id)"},
    ],
    "edge_computes": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_entity_id", "type": "UUID", "nullable": False, "fk": "physical_entity(entity_id)", "comment": "源表"},
        {"name": "target_metric_id", "type": "UUID", "nullable": False, "fk": "semantic_metric(metric_id)", "comment": "目标指标"},
        {"name": "compute_method", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Aggregation', 'Direct_Extract', 'Window_Function')"},
        {"name": "update_frequency", "type": "VARCHAR(50)", "nullable": True},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_entity_id, target_metric_id)"},
    ],
    "edge_belongs_to": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_dimension_id", "type": "UUID", "nullable": False, "fk": "semantic_dimension(dimension_id)", "comment": "维度"},
        {"name": "target_entity_id", "type": "UUID", "nullable": False, "fk": "physical_entity(entity_id)", "comment": "物理实体"},
        {"name": "is_primary_source", "type": "BOOLEAN", "nullable": True, "default": "TRUE"},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_dimension_id, target_entity_id)"},
    ],
    "edge_has_attribute": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_term_id", "type": "UUID", "nullable": False, "fk": "semantic_term(term_id)", "comment": "术语"},
        {"name": "target_dimension_id", "type": "UUID", "nullable": False, "fk": "semantic_dimension(dimension_id)", "comment": "维度"},
        {"name": "weight", "type": "INT", "nullable": True, "default": "1"},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_term_id, target_dimension_id)"},
    ],
    "edge_describes": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_evidence_id", "type": "UUID", "nullable": False, "fk": "knowledge_evidence(evidence_id)", "comment": "证据"},
        {"name": "target_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Entity', 'Metric', 'Dimension', 'Term')", "comment": "目标类型"},
        {"name": "target_id", "type": "UUID", "nullable": False, "comment": "目标 ID"},
        {"name": "relevance_score", "type": "INT", "nullable": True, "check": "BETWEEN 0 AND 100"},
        {"name": "applied_scenario", "type": "VARCHAR(100)", "nullable": True},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_evidence_id, target_type, target_id)"},
    ],
    "edge_restricts": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_policy_id", "type": "UUID", "nullable": False, "fk": "governance_policy(policy_id)", "comment": "策略"},
        {"name": "target_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Entity', 'Dimension', 'Action')", "comment": "目标类型"},
        {"name": "target_id", "type": "UUID", "nullable": False, "comment": "目标 ID"},
        {"name": "enforcement_level", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Strict', 'Warning', 'Audit_Only')"},
        {"name": "applied_roles", "type": "TEXT[]", "nullable": True},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_policy_id, target_type, target_id)"},
    ],
    "edge_triggers": [
        {"name": "edge_id", "type": "UUID", "nullable": False, "default": "uuid_generate_v4()", "comment": "主键"},
        {"name": "source_type", "type": "VARCHAR(50)", "nullable": True, "check": "IN ('Entity', 'Metric')", "comment": "源类型"},
        {"name": "source_id", "type": "UUID", "nullable": False, "comment": "源 ID"},
        {"name": "target_action_id", "type": "UUID", "nullable": False, "fk": "agent_action(action_id)", "comment": "目标动作"},
        {"name": "trigger_condition", "type": "VARCHAR(100)", "nullable": False, "comment": "触发条件"},
        {"name": "is_blocking", "type": "BOOLEAN", "nullable": True, "default": "FALSE"},
        {"name": "llm_context", "type": "TEXT", "nullable": True},
        {"name": "status", "type": "VARCHAR(20)", "nullable": True, "default": "'Active'"},
        {"name": "created_at", "type": "TIMESTAMP WITH TIME ZONE", "nullable": True, "default": "CURRENT_TIMESTAMP"},
        {"name": "_unique", "type": "-", "comment": "UNIQUE(source_type, source_id, target_action_id)"},
    ],
}

TABLE_NAMES = list(SEMANTIC_LAYER_SCHEMAS.keys())

TableName = Literal[
    "semantic_term", "physical_entity", "semantic_dimension", "semantic_metric",
    "knowledge_evidence", "governance_policy", "agent_action",
    "edge_has_join", "edge_computes", "edge_belongs_to", "edge_has_attribute",
    "edge_describes", "edge_restricts", "edge_triggers",
]


def _format_schema(table_name: str, columns: list[dict]) -> str:
    """将 schema 格式化为可读字符串（含表名与列信息）。"""
    lines = [f"表名: {table_name}", "列:", "---"]
    for col in columns:
        name = col.get("name", "")
        if name.startswith("_"):
            lines.append(f"  {col.get('comment', name)}")
            continue
        typ = col.get("type", "")
        nullable = "NULL" if col.get("nullable", True) else "NOT NULL"
        extra = []
        if col.get("unique"):
            extra.append("UNIQUE")
        if col.get("default"):
            extra.append(f"DEFAULT {col['default']}")
        if col.get("check"):
            extra.append(f"CHECK({col['check']})")
        if col.get("fk"):
            extra.append(f"REFERENCES {col['fk']}")
        if col.get("comment"):
            extra.append(f"-- {col['comment']}")
        line = f"  {name}: {typ} {nullable}"
        if extra:
            line += "  " + " | ".join(extra)
        lines.append(line)
    return "\n".join(lines)


def _schema_to_json(table_name: str, columns: list[dict]) -> str:
    """返回表 schema 的 JSON 字符串。"""
    return json.dumps({"table": table_name, "columns": columns}, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 通用工具：按表名查询 schema
# ---------------------------------------------------------------------------

@tool
def get_semantic_layer_table_schema(
    table_name: TableName,
    format: Literal["text", "json"] = "text",
) -> str:
    """返回语义层中指定表的 schema（列名、类型、约束等）。

    Args:
        table_name: 表名。可选: semantic_term, physical_entity, semantic_dimension, semantic_metric,
            knowledge_evidence, governance_policy, agent_action,
            edge_has_join, edge_computes, edge_belongs_to, edge_has_attribute,
            edge_describes, edge_restricts, edge_triggers
        format: 返回格式。"text" 为可读文本，"json" 为 JSON。

    Returns:
        该表的 schema 描述。
    """
    if table_name not in SEMANTIC_LAYER_SCHEMAS:
        return json.dumps({"error": f"未知表: {table_name}", "available_tables": TABLE_NAMES}, ensure_ascii=False, indent=2)
    columns = SEMANTIC_LAYER_SCHEMAS[table_name]
    if format == "json":
        return _schema_to_json(table_name, columns)
    return _format_schema(table_name, columns)


@tool
def list_semantic_layer_tables() -> str:
    """列出语义层中所有表名（点表 + 边表），供 get_semantic_layer_table_schema 使用。"""
    return json.dumps({"tables": TABLE_NAMES, "count": len(TABLE_NAMES)}, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 每表一个独立 tool（agent 可直接按表名调用）
# ---------------------------------------------------------------------------

def _make_table_schema_tool(tbl: str, desc: str):
    """为单表生成一个返回 schema 的 tool。"""
    def _run(format: Literal["text", "json"] = "text") -> str:
        if tbl not in SEMANTIC_LAYER_SCHEMAS:
            return json.dumps({"error": f"未知表: {tbl}"}, ensure_ascii=False, indent=2)
        cols = SEMANTIC_LAYER_SCHEMAS[tbl]
        if format == "json":
            return _schema_to_json(tbl, cols)
        return _format_schema(tbl, cols)

    return StructuredTool.from_function(
        func=_run,
        name=f"get_{tbl}_schema",
        description=desc,
    )


# 点表
get_semantic_term_schema = _make_table_schema_tool("semantic_term", "返回业务术语表 semantic_term 的 schema")
get_physical_entity_schema = _make_table_schema_tool("physical_entity", "返回物理实体表 physical_entity 的 schema")
get_semantic_dimension_schema = _make_table_schema_tool("semantic_dimension", "返回业务维度表 semantic_dimension 的 schema")
get_semantic_metric_schema = _make_table_schema_tool("semantic_metric", "返回业务指标表 semantic_metric 的 schema")
get_knowledge_evidence_schema = _make_table_schema_tool("knowledge_evidence", "返回知识证据表 knowledge_evidence 的 schema")
get_governance_policy_schema = _make_table_schema_tool("governance_policy", "返回治理策略表 governance_policy 的 schema")
get_agent_action_schema = _make_table_schema_tool("agent_action", "返回动作与工具表 agent_action 的 schema")

# 边表
get_edge_has_join_schema = _make_table_schema_tool("edge_has_join", "返回表关联路径 edge_has_join 的 schema")
get_edge_computes_schema = _make_table_schema_tool("edge_computes", "返回指标血缘 edge_computes 的 schema")
get_edge_belongs_to_schema = _make_table_schema_tool("edge_belongs_to", "返回维度归属 edge_belongs_to 的 schema")
get_edge_has_attribute_schema = _make_table_schema_tool("edge_has_attribute", "返回术语属性 edge_has_attribute 的 schema")
get_edge_describes_schema = _make_table_schema_tool("edge_describes", "返回知识证据挂载 edge_describes 的 schema")
get_edge_restricts_schema = _make_table_schema_tool("edge_restricts", "返回安全治理拦截 edge_restricts 的 schema")
get_edge_triggers_schema = _make_table_schema_tool("edge_triggers", "返回系统动作触发 edge_triggers 的 schema")


def get_all_semantic_layer_schema_tools() -> list:
    """返回所有语义层 schema 相关 tools，供 agent 注册。"""
    return [
        list_semantic_layer_tables,
        get_semantic_layer_table_schema,
        get_semantic_term_schema,
        get_physical_entity_schema,
        get_semantic_dimension_schema,
        get_semantic_metric_schema,
        get_knowledge_evidence_schema,
        get_governance_policy_schema,
        get_agent_action_schema,
        get_edge_has_join_schema,
        get_edge_computes_schema,
        get_edge_belongs_to_schema,
        get_edge_has_attribute_schema,
        get_edge_describes_schema,
        get_edge_restricts_schema,
        get_edge_triggers_schema,
    ]
