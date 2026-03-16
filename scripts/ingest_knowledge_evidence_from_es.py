from __future__ import annotations

"""Ingest ES text chunks into the semantic-layer table `knowledge_evidence`.

设计目的：
- 将业务层的非结构化文档 chunk（存放在 Elasticsearch 中）抽取为“知识证据”，统一落盘到
  PostgreSQL 语义层的 `knowledge_evidence` 表中；
- 后续 Agent 在 Phase 1 中可以通过 search_knowledge_evidence 工具直接在语义层里检索这些证据，
  而不需要再去调用 ES，从而形成：
    - 结构化线：semantic_metric / edge_* → get_data_from_source
    - 证据线：knowledge_evidence → search_knowledge_evidence
"""

import os
from typing import Iterable, List, Optional, Tuple

import psycopg2
from elasticsearch import Elasticsearch
from psycopg2.extras import execute_batch

from config.settings import get_settings


def _get_es_client() -> Elasticsearch:
    """Create Elasticsearch client using existing settings (same as unstructured.tools)."""
    settings = get_settings()
    kwargs: dict = {"verify_certs": settings.es_verify_certs}
    if settings.es_user and settings.es_password:
        kwargs["basic_auth"] = (settings.es_user, settings.es_password)
    return Elasticsearch(settings.es_host, **kwargs)


def _get_pg_conn():
    """Create a psycopg2 connection from POSTGRESQL_DATASOURCE_URL.

    支持以下两种形式：
      - postgresql://user:pass@host:5432/db
      - postgresql+psycopg2://user:pass@host:5432/db
    """
    settings = get_settings()
    url = settings.postgresql_datasource_url
    if not url:
        raise RuntimeError("postgresql_datasource_url 未配置，无法写入 knowledge_evidence")
    if "://" not in url:
        raise RuntimeError(f"POSTGRESQL_DATASOURCE_URL 格式不合法: {url}")
    scheme, rest = url.split("://", 1)
    # 兼容 postgresql+psycopg2:// 这种写法：去掉 +psycopg2，保留完整 URL 给 psycopg2 解析
    base_scheme = scheme.split("+", 1)[0]
    if base_scheme != "postgresql":
        raise RuntimeError(f"仅支持 postgresql 协议，当前为: {base_scheme}")
    clean_url = f"postgresql://{rest}"
    return psycopg2.connect(clean_url)


def _embed_texts(texts: List[str]) -> List[Optional[List[float]]]:
    """Batch embed texts using local BAAI/bge-m3 embeddings.

    使用 sentence-transformers 在本机加载 BAAI/bge-m3 模型，生成 1024 维向量，
    与语义层 knowledge_evidence.embedding (vector(1024)) 对齐。
    如果本机缺少依赖或模型加载失败，则返回 None 占位，后续仍可通过 ILIKE 检索。
    """
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return [None for _ in texts]

    try:
        model = SentenceTransformer("BAAI/bge-m3")
        # normalize_embeddings=True 方便使用 cosine 相似度
        emb = model.encode(texts, normalize_embeddings=True)
        return [e.tolist() for e in emb]
    except Exception:
        return [None for _ in texts]


def _iter_es_chunks(es: Elasticsearch, index: str, page_size: int = 500) -> Iterable[dict]:
    """Scan ES index for chunks, yielding {chunk_id, text} dicts.

    假定 ES index 中至少有字段：
      - chunk_id
      - text
    """
    resp = es.search(
        index=index,
        body={"query": {"match_all": {}}, "_source": ["chunk_id", "text"]},
        size=page_size,
        scroll="1m",
    )
    scroll_id = resp.get("_scroll_id")
    hits = resp.get("hits", {}).get("hits", [])
    while hits:
        for h in hits:
            src = h.get("_source", {})
            yield {
                "chunk_id": src.get("chunk_id", h.get("_id")),
                "text": src.get("text", "") or "",
            }
        resp = es.scroll(scroll_id=scroll_id, scroll="1m")
        scroll_id = resp.get("_scroll_id")
        hits = resp.get("hits", {}).get("hits", [])


def _upsert_knowledge_evidence(rows: List[Tuple]) -> None:
    """Insert evidence rows into knowledge_evidence, skipping existing names."""
    if not rows:
        return

    conn = _get_pg_conn()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            sql = """
            INSERT INTO knowledge_evidence
                (name, evidence_type, raw_text, confidence_score, llm_context, embedding, status)
            SELECT %s, %s, %s, %s, %s, %s, 'Active'
            WHERE NOT EXISTS (
                SELECT 1 FROM knowledge_evidence ke WHERE ke.name = %s
            )
            """
            params = []
            for row in rows:
                (name, evidence_type, raw_text, confidence_score, llm_context, embedding) = row
                params.append(
                    (
                        name,
                        evidence_type,
                        raw_text,
                        confidence_score,
                        llm_context,
                        embedding,
                        name,  # 用于 NOT EXISTS
                    )
                )
            execute_batch(cur, sql, params, page_size=100)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ingest_from_es(batch_size: int = 100) -> None:
    """Main entry: read chunks from ES and upsert into knowledge_evidence."""
    settings = get_settings()
    es = _get_es_client()
    index = settings.es_index_documents

    buffer: List[Tuple] = []
    texts_for_embedding: List[str] = []

    total = 0
    for doc in _iter_es_chunks(es, index=index):
        chunk_id = doc["chunk_id"]
        text = (doc["text"] or "").strip()
        if not text:
            continue

        name = f"chunk:{chunk_id}"
        # 在语义层中不再关心具体来源系统，evidence_type 表示语义类型；
        # 无法明确时置为 None（NULL）。
        evidence_type = None
        raw_text = text
        # llm_context 可截断以控制单条上下文大小
        llm_context = text[:1000]
        confidence_score = 100  # 默认值，可按业务规则调整

        buffer.append(
            (
                name,
                evidence_type,
                raw_text,
                confidence_score,
                llm_context,
                None,  # embedding 占位，稍后填充
            )
        )
        texts_for_embedding.append(llm_context)

        if len(buffer) >= batch_size:
            embeddings = _embed_texts(texts_for_embedding)
            rows_with_embed: List[Tuple] = []
            for row, emb in zip(buffer, embeddings):
                (name, evidence_type, raw_text, confidence_score, llm_context, _) = row
                rows_with_embed.append(
                    (
                        name,
                        evidence_type,
                        raw_text,
                        llm_context,
                        confidence_score,
                        emb,
                    )
                )
            _upsert_knowledge_evidence(rows_with_embed)
            total += len(rows_with_embed)
            print(f"Ingested {total} chunks into knowledge_evidence ...")
            buffer.clear()
            texts_for_embedding.clear()

    if buffer:
        embeddings = _embed_texts(texts_for_embedding)
        rows_with_embed: List[Tuple] = []
        for row, emb in zip(buffer, embeddings):
            (name, evidence_type, raw_text, confidence_score, llm_context, _) = row
            rows_with_embed.append(
                (
                    name,
                    evidence_type,
                    raw_text,
                    confidence_score,
                    llm_context,
                    emb,
                )
            )
        _upsert_knowledge_evidence(rows_with_embed)
        total += len(rows_with_embed)
        print(f"Ingested total {total} chunks into knowledge_evidence.")


if __name__ == "__main__":
    ingest_from_es()

