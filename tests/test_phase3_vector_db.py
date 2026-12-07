"""Phase 3 vector database & FastEmbed ONNX verification tests."""

import json
import time

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.app.config import get_settings
from src.ingest.build_index import load_embedder


def test_phase3_chroma_index_and_fastembed_query() -> None:
    settings = get_settings()
    assert settings.chroma_dir.is_dir(), f"Missing Chroma directory: {settings.chroma_dir}"

    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    collection = client.get_collection(name=settings.chroma_collection)
    assert collection.count() == 3000

    # Check embedding dimension and disk footprint
    report_file = settings.processed_dir / "index_report.json"
    assert report_file.is_file(), "Missing data/processed/index_report.json"
    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["embedding_dim"] == 384
    assert report["collection_count"] == 3000
    assert report["chroma_disk_mb"] < 150

    # Warm semantic query latency check (< 100 ms)
    embedder = load_embedder(
        model_name=settings.embedding_model,
        cache_dir=settings.model_cache_dir,
    )
    # Warm-up pass
    _ = next(embedder.embed(["warmup query"])).tolist()

    t0 = time.perf_counter()
    q_vec = next(embedder.embed(["light college friendship comedy"])).tolist()
    res = collection.query(query_embeddings=[q_vec], n_results=5)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    ids = res["ids"][0]
    metas = res["metadatas"][0]
    assert len(ids) == 5
    assert all(tid.startswith(("m_", "tv_")) for tid in ids)
    assert all(
        {"title_id", "type", "title", "language", "certification_in", "free_to_watch"} <= set(m.keys())
        for m in metas
    )
    assert elapsed_ms < 100.0, f"Warm semantic query took {elapsed_ms:.2f} ms (expected < 100 ms)"
