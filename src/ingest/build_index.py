"""Phase 3: Embed enriched chunks with FastEmbed (ONNX) and persist in local ChromaDB."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings
from fastembed import TextEmbedding

from src.app.config import get_settings


def _directory_size_mb(path: Path) -> float:
    """Compute total disk usage in megabytes for a directory."""
    total_bytes = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total_bytes / (1024 * 1024), 2)


def load_embedder(model_name: str, cache_dir: Path) -> TextEmbedding:
    """Load FastEmbed ONNX model from local cache first, downloading only if absent."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        return TextEmbedding(
            model_name=model_name,
            cache_dir=str(cache_dir),
            local_files_only=True,
        )
    except Exception:
        os.environ.pop("HF_HUB_OFFLINE", None)
        return TextEmbedding(
            model_name=model_name,
            cache_dir=str(cache_dir),
            local_files_only=False,
        )


def build_vector_index(
    chunks_path: Path | None = None,
    chroma_dir: Path | None = None,
    collection_name: str | None = None,
    embedding_model_name: str | None = None,
    rebuild: bool = False,
    batch_size: int = 64,
) -> dict[str, Any]:
    """Embed all chunks using FastEmbed (BAAI/bge-small-en-v1.5) and persist in ChromaDB."""
    settings = get_settings()
    chunks_file = chunks_path or (settings.processed_dir / "chunks.json")
    db_dir = chroma_dir or settings.chroma_dir
    coll_name = collection_name or settings.chroma_collection
    model_name = embedding_model_name or settings.embedding_model

    db_dir.mkdir(parents=True, exist_ok=True)
    chunks: list[dict[str, Any]] = json.loads(chunks_file.read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    embedder = load_embedder(model_name=model_name, cache_dir=settings.model_cache_dir)

    client = chromadb.PersistentClient(
        path=str(db_dir),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    if rebuild:
        existing = {c.name for c in client.list_collections()}
        if coll_name in existing:
            client.delete_collection(name=coll_name)

    collection = client.get_or_create_collection(
        name=coll_name,
        metadata={"hnsw:space": "cosine"},
    )

    embedding_dim = 0
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        ids = [c["id"] for c in batch]
        docs = [c["document"] for c in batch]
        metas = [c["metadata"] for c in batch]
        vecs = [vec.tolist() for vec in embedder.embed(docs, batch_size=batch_size)]
        if not embedding_dim and vecs:
            embedding_dim = len(vecs[0])
        collection.upsert(
            ids=ids,
            documents=docs,
            metadatas=metas,
            embeddings=vecs,
        )

    total_build_sec = round(time.perf_counter() - t0, 2)

    # Warm query latency check
    sample_query = "light college friendship comedy"
    q_start = time.perf_counter()
    q_vec = next(embedder.embed([sample_query])).tolist()
    q_res = collection.query(query_embeddings=[q_vec], n_results=5)
    query_ms = round((time.perf_counter() - q_start) * 1000, 2)

    report = {
        "chunks_file": str(chunks_file),
        "chroma_dir": str(db_dir),
        "collection_name": coll_name,
        "embedding_model": model_name,
        "embedding_dim": embedding_dim,
        "collection_count": collection.count(),
        "rebuild": rebuild,
        "total_build_seconds": total_build_sec,
        "chroma_disk_mb": _directory_size_mb(db_dir),
        "sample_query": sample_query,
        "sample_query_ms": query_ms,
        "sample_top_titles": [
            meta.get("title") for meta in (q_res.get("metadatas") or [[]])[0]
        ],
    }

    report_path = settings.processed_dir / "index_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Build local ChromaDB vector index with FastEmbed.")
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Delete and recreate the collection before indexing.",
    )
    args = parser.parse_args()
    report = build_vector_index(rebuild=args.rebuild)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
