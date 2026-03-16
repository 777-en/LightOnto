"""Tools to search knowledge_evidence in the semantic layer.

These tools expose the PostgreSQL semantic-layer table `knowledge_evidence`
to the Agent so that it can retrieve non-structured evidence chunks (such as
indicator definitions, calculation logic, golden SQL, meeting notes, etc.)
as part of Phase 1 reasoning.
"""
from __future__ import annotations

import json
from typing import List, Optional

import psycopg2
from langchain_core.tools import tool

from config.settings import get_settings


def _get_pg_conn():
    """Create a psycopg2 connection from POSTGRESQL_DATASOURCE_URL.

    支持 postgresql:// 或 postgresql+psycopg2:// 两种写法。
    """
    settings = get_settings()
    url = settings.postgresql_datasource_url
    if not url:
        raise RuntimeError("postgresql_datasource_url 未配置，无法查询 knowledge_evidence")
    if "://" not in url:
        raise RuntimeError(f"POSTGRESQL_DATASOURCE_URL 格式不合法: {url}")
    scheme, rest = url.split("://", 1)
    base_scheme = scheme.split("+", 1)[0]
    if base_scheme != "postgresql":
        raise RuntimeError(f"仅支持 postgresql 协议，当前为: {base_scheme}")
    clean_url = f"postgresql://{rest}"
    return psycopg2.connect(clean_url)


def _embed_query(text: str) -> Optional[List[float]]:
    """Embed the query text into a 1024-dim vector using local BAAI/bge-m3.

    若本机缺少依赖或模型加载失败，返回 None，调用方会回退到关键字检索。
    """
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None

    try:
        model = SentenceTransformer("BAAI/bge-m3")
        emb = model.encode([text], normalize_embeddings=True)[0]
        return emb.tolist()
    except Exception:
        return None


@tool
def search_knowledge_evidence(question: str, top_k: int = 5) -> str:
    """在语义层 knowledge_evidence 表中检索与问题最相关的业务证据/文本片段。

    优先使用向量相似度（embedding <-> 问题向量），若无向量则退回 ILIKE 关键字检索。
    典型用途：查找某个指标的计算逻辑、业务口径说明、金标准 SQL 等。

    Args:
        question: 用户问题或待检索的语句（中文或英文）。
        top_k: 返回的证据数量上限，默认 5。

    Returns:
        JSON 字符串，格式为:
        [
          {
            "evidence_id": "...",
            "name": "chunk:xxx 或业务标题",
            "evidence_type": "Golden_SQL / Wiki_Rule / Meeting_Note 等",
            "llm_context": "供 LLM 使用的精华片段",
            "confidence_score": 0-100,
          },
          ...
        ]
    """
    conn = _get_pg_conn()
    try:
        with conn.cursor() as cur:
            emb = _embed_query(question)
            if emb is not None:
                # Use pgvector similarity if embeddings are present.
                sql = """
                    SELECT evidence_id, name, evidence_type, llm_context, confidence_score
                    FROM knowledge_evidence
                    WHERE status = 'Active' AND embedding IS NOT NULL
                    ORDER BY embedding <-> %s::vector
                    LIMIT %s
                """
                cur.execute(sql, (emb, top_k))
            else:
                # Fallback: simple keyword search over llm_context / raw_text.
                like = f"%{question}%"
                sql = """
                    SELECT evidence_id, name, evidence_type, llm_context, confidence_score
                    FROM knowledge_evidence
                    WHERE status = 'Active'
                      AND (llm_context ILIKE %s OR raw_text ILIKE %s)
                    ORDER BY confidence_score DESC NULLS LAST, created_at DESC
                    LIMIT %s
                """
                cur.execute(sql, (like, like, top_k))

            rows = cur.fetchall()
            results = [
                {
                    "evidence_id": str(r[0]),
                    "name": r[1],
                    "evidence_type": r[2],
                    "llm_context": r[3],
                    "confidence_score": r[4],
                }
                for r in rows
            ]
            return json.dumps(results, ensure_ascii=False, indent=2)
    finally:
        conn.close()


def get_knowledge_evidence_tools():
    """Return all tools related to knowledge_evidence for the unified agent."""
    return [search_knowledge_evidence]

