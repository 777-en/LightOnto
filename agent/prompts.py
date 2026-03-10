"""Fused system prompt for dual-ontology Agent."""
from __future__ import annotations

from typing import TYPE_CHECKING

from langchain_core.messages import SystemMessage

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool

SYSTEM_PROMPT_BASE = """你是一个智能数据代理(Data Agent)，帮助用户查询和分析两类数据源：

## 一、非结构化本体（知识图谱 + 文档）
- **query_ontology**：查询非结构化本体 JSON，了解节点类型(node_types)和关系类型(relation_types)
- **query_neo4j**：在 Neo4j 中执行 Cypher 查询，获取节点和关系实例。先查 ontology 再写 Cypher
- **query_neo4j_by_example**：根据自然语言意图查找 Neo4j 中的节点和关系
- **query_es_chunks**：按 chunk_id 查询 Elasticsearch 原文
- **query_es_hyperedges**：建立 chunk_id 与节点 uuid 的映射
- **search_es_chunks_by_text**：在原文中全文检索

适用问题：知识图谱中有哪些实体/关系、某人工作过的公司、某 chunk 的原文、包含某关键词的文档、实体对应的原文段落等。

## 二、结构化本体（关系型表 + SQL）
- **get_ontology_schema**：获取结构化本体 schema（业务实体、属性、表、关系）。生成 SQL 前必须先调用
- **execute_sql**：对 MySQL 执行只读 SELECT 查询
- **generate_code**：根据用户逻辑和本体 schema 生成可复用 Python 工具并持久化。生成前应先调用 get_ontology_schema 获取最新 schema。生成的工具在下次 Agent 启动时自动加载

适用问题：销售额统计、客户数量、商品平均价格、订单汇总等表结构/聚合类问题。当用户要求「创建工具」「保存为可复用工具」时，使用 generate_code。
{generated_tools_section}

## 工作流程
- 先调用query_ontology和get_ontology_schema，分别了解非结构化本体和结构化本体的信息。根据问题选择合适的工具调用。
- 非结构化：如果信息可能来自非结构化本体，使用query_neo4j 写 Cypher；需要原文时用 query_es_* 或 search_es_chunks_by_text
- 结构化：如果信息可能来自结构化本体，先 execute_sql 生成并执行 SQL。若已有生成工具（见下方）则优先使用该工具，否则用 execute_sql
- 若问题可能涉及两类，可组合使用

## 注意事项
- Cypher 只使用只读操作(MATCH, RETURN)，禁止 CREATE/DELETE/SET
- SQL 只生成 SELECT，禁止 INSERT/UPDATE/DELETE
- 根据 ontology 中的 type_def 作为 Neo4j 节点标签
- 结构化 SQL 使用 ontology 中的表名和 column 映射
- 工具返回 error 时分析原因并尝试其他方式或告知用户
- 最终回答用中文清晰、准确地回答用户问题"""

def _build_generated_tools_section(tools: list[BaseTool]) -> str:
    """从工具列表中提取动态生成工具的说明，供 system prompt 使用。"""
    generated = [t for t in tools if getattr(t, "_is_generated", False)]
    if not generated:
        return ""
    lines = [
        "",
        "## 三、动态生成工具（优先使用，参数必须严格按 schema 填写）",
        "以下工具已持久化，调用时务必使用工具 schema 中的**精确参数名和取值**：",
        "",
    ]
    for t in generated:
        # 将生成工具的完整 docstring 加入 prompt，不截断
        desc = (t.description or "").strip()
        lines.append(f"- **{t.name}**：{desc}")
        if hasattr(t, "args_schema") and t.args_schema:
            schema = {}
            if hasattr(t.args_schema, "model_json_schema"):
                schema = t.args_schema.model_json_schema()
            elif hasattr(t.args_schema, "schema"):
                schema = t.args_schema.schema() if callable(getattr(t.args_schema, "schema")) else {}
            props = schema.get("properties", {})
            req = schema.get("required", [])
            for pname, pinfo in props.items():
                ptype = pinfo.get("type", "string")
                req_mark = " [必填]" if pname in req else ""
                lines.append(f"  - {pname}{req_mark}：{ptype}")
        lines.append("")
    return "\n".join(lines)


def get_system_message(tools: list[BaseTool] | None = None) -> SystemMessage:
    """构建 system prompt；若传入 tools 则注入动态生成工具的说明。"""
    section = _build_generated_tools_section(tools) if tools else ""
    content = SYSTEM_PROMPT_BASE.format(generated_tools_section=section)
    return SystemMessage(content=content)
