"""Tools for unstructured ontology — Neo4j, Elasticsearch, JSON ontology."""
import json
from pathlib import Path
from typing import Optional

from langchain_core.tools import tool

from config.settings import get_settings


# --- Ontology Tool ---

def _load_ontology() -> dict:
    """Load ontology from JSON file."""
    settings = get_settings()
    path = Path(settings.ontology_path)
    if not path.exists():
        return {"error": f"Ontology file not found: {path}"}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@tool
def query_ontology(
    query_type: str = "all",
    node_type: Optional[str] = None,
    relation_type: Optional[str] = None,
) -> str:
    """查询非结构化本体定义，了解知识图谱的 schema 结构（节点类型、关系类型）。

    Args:
        query_type: 查询类型。可选: "all"(全部)、"node_types"(仅节点类型)、"relation_types"(仅关系类型)
        node_type: 可选，指定节点类型名获取详细信息
        relation_type: 可选，指定关系类型名获取详细信息

    Returns:
        本体定义的 JSON 或文本描述
    """
    ont = _load_ontology()
    if "error" in ont:
        return json.dumps(ont, ensure_ascii=False, indent=2)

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

    return json.dumps(result, ensure_ascii=False, indent=2)


# --- Neo4j Tool ---

def _get_neo4j_driver():
    """Lazy import and create Neo4j driver."""
    from neo4j import GraphDatabase

    settings = get_settings()
    return GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )


@tool
def query_neo4j(cypher_query: str) -> str:
    """在 Neo4j 知识图谱中执行 Cypher 查询，获取节点和关系实例。

    Args:
        cypher_query: Cypher 查询语句。注意：只支持只读查询(SELECT)，不要使用 CREATE/UPDATE/DELETE。
                     示例: MATCH (p:Person)-[:WORK_AT]->(c:Company) RETURN p.name, c.name LIMIT 10

    Returns:
        查询结果，JSON 格式
    """
    cypher_upper = cypher_query.upper().strip()
    if any(x in cypher_upper for x in ["CREATE", "DELETE", "SET", "REMOVE", "MERGE", "DETACH"]):
        return json.dumps({"error": "只支持只读查询，禁止写入操作"}, ensure_ascii=False)

    try:
        driver = _get_neo4j_driver()
        with driver.session() as session:
            result = session.run(cypher_query)
            records = [dict(r) for r in result]

            def serialize(obj):
                if hasattr(obj, "element_id"):
                    props = {}
                    if hasattr(obj, "keys"):
                        props = {k: serialize(obj[k]) for k in obj.keys()}
                    return {
                        "id": getattr(obj, "element_id", str(obj)),
                        "labels": list(getattr(obj, "labels", []) or []),
                        "properties": props,
                    }
                if isinstance(obj, dict):
                    return {k: serialize(v) for k, v in obj.items()}
                if isinstance(obj, (list, tuple)):
                    return [serialize(x) for x in obj]
                return obj

            records = serialize(records)
        driver.close()
        return json.dumps(records, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


@tool
def query_neo4j_by_example(
    intent: str,
    node_labels: Optional[str] = None,
    relation_type: Optional[str] = None,
    limit: int = 20,
) -> str:
    """根据自然语言意图，在 Neo4j 中查找相关节点和关系。适合不熟悉 Cypher 时使用。

    Args:
        intent: 查询意图的自然语言描述，如"查找所有人物及其工作公司"
        node_labels: 可选，节点标签，逗号分隔，如 "Person,Company"
        relation_type: 可选，关系类型，如 WORK_AT
        limit: 返回结果数量上限，默认 20

    Returns:
        查询结果的文本描述
    """
    cypher = f"MATCH (n) RETURN n LIMIT {limit}"
    if node_labels and relation_type:
        labels = [l.strip() for l in node_labels.split(",")]
        if len(labels) >= 2:
            cypher = f"MATCH (a:{labels[0]})-[r:{relation_type}]->(b:{labels[1]}) RETURN a, r, b LIMIT {limit}"
        elif len(labels) == 1:
            cypher = f"MATCH (n:{labels[0]}) RETURN n LIMIT {limit}"
    elif node_labels:
        labels = [l.strip() for l in node_labels.split(",")]
        cypher = f"MATCH (n:{labels[0]}) RETURN n LIMIT {limit}"
    return query_neo4j.invoke({"cypher_query": cypher})


# --- Elasticsearch Tools ---

def _get_es_client():
    """Create Elasticsearch client (supports ES 8.x with basic_auth)."""
    from elasticsearch import Elasticsearch

    settings = get_settings()
    kwargs: dict = {"verify_certs": settings.es_verify_certs}
    if settings.es_user and settings.es_password:
        kwargs["basic_auth"] = (settings.es_user, settings.es_password)
    return Elasticsearch(settings.es_host, **kwargs)


@tool
def query_es_chunks(
    chunk_ids: str,
    max_chunks: int = 5,
) -> str:
    """从 Elasticsearch 的 document_report 表按 chunk_id 查询原始文本 chunk。

    Args:
        chunk_ids: chunk_id 列表，逗号分隔，如 "chunk_1,chunk_2,chunk_3"
        max_chunks: 最多返回的 chunk 数量，默认 5

    Returns:
        每个 chunk 的 chunk_id 和 text 内容
    """
    settings = get_settings()
    ids = [x.strip() for x in chunk_ids.split(",") if x.strip()][:max_chunks]
    if not ids:
        return json.dumps({"error": "chunk_ids 不能为空"}, ensure_ascii=False)

    try:
        es = _get_es_client()
        body = {
            "query": {"terms": {"chunk_id": ids}},
            "size": max_chunks,
            "_source": ["chunk_id", "text"],
        }
        resp = es.search(index=settings.es_index_documents, body=body)
        hits = resp.get("hits", {}).get("hits", [])
        if not hits:
            body = {"query": {"ids": {"values": ids}}, "size": max_chunks}
            resp = es.search(index=settings.es_index_documents, body=body)
            hits = resp.get("hits", {}).get("hits", [])

        results = []
        for h in hits:
            src = h.get("_source", {})
            results.append({
                "chunk_id": src.get("chunk_id", h.get("_id")),
                "text": src.get("text", ""),
            })
        return json.dumps(results, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


@tool
def query_es_hyperedges(
    chunk_ids: Optional[str] = None,
    uuids: Optional[str] = None,
    max_results: int = 20,
) -> str:
    """查询 hyperedges 表，建立 chunk_id 与节点 uuid 的映射。

    可以从 chunk_id 查该 chunk 中包含的节点 uuid 列表，或从 uuid 反查 chunk_id。

    Args:
        chunk_ids: 可选，chunk_id 列表，逗号分隔
        uuids: 可选，节点 uuid 列表，逗号分隔
        max_results: 返回结果数量上限

    Returns:
        映射关系，格式为 [{chunk_id, uuids}] 或根据查询参数的对应结果
    """
    settings = get_settings()
    try:
        es = _get_es_client()
        if chunk_ids:
            ids = [x.strip() for x in chunk_ids.split(",") if x.strip()][:max_results]
            body = {
                "query": {"terms": {"chunk_id": ids}},
                "size": max_results,
                "_source": ["chunk_id", "uuids"],
            }
            resp = es.search(index=settings.es_index_hyperedges, body=body)
        elif uuids:
            uuid_list = [x.strip() for x in uuids.split(",") if x.strip()][:max_results]
            body = {
                "query": {"terms": {"uuids": uuid_list}},
                "size": max_results,
                "_source": ["chunk_id", "uuids"],
            }
            resp = es.search(index=settings.es_index_hyperedges, body=body)
        else:
            return json.dumps({"error": "必须提供 chunk_ids 或 uuids 之一"}, ensure_ascii=False)

        hits = resp.get("hits", {}).get("hits", [])
        results = [h.get("_source", {}) for h in hits]
        return json.dumps(results, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


@tool
def search_es_chunks_by_text(query: str, size: int = 5) -> str:
    """在 document_report 的 text 字段中做全文检索，找到相关的 chunk。

    Args:
        query: 检索关键词或短语
        size: 返回的 chunk 数量，默认 5

    Returns:
        匹配的 chunk 列表，含 chunk_id 和 text
    """
    settings = get_settings()
    try:
        es = _get_es_client()
        body = {
            "query": {"match": {"text": query}},
            "size": size,
            "_source": ["chunk_id", "text"],
        }
        resp = es.search(index=settings.es_index_documents, body=body)
        hits = resp.get("hits", {}).get("hits", [])
        results = [
            {"chunk_id": h.get("_source", {}).get("chunk_id", h.get("_id")), "text": h.get("_source", {}).get("text", "")}
            for h in hits
        ]
        return json.dumps(results, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


UNSTRUCTURED_TOOLS = [
    query_ontology,
    query_neo4j,
    query_neo4j_by_example,
    query_es_chunks,
    query_es_hyperedges,
    search_es_chunks_by_text,
]
