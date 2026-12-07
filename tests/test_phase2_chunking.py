"""Phase 2 enriched atomic chunking verification tests."""

import json

from src.app.config import get_settings
from src.ingest.chunk_data import run_chunking_pipeline


def test_phase2_enriched_chunks_created_and_valid() -> None:
    settings = get_settings()
    report = run_chunking_pipeline(
        catalog_path=settings.processed_catalog_file,
        output_dir=settings.processed_dir,
    )

    assert report["total_chunks"] == 3000
    assert report["word_count_stats"]["max"] <= 250

    chunks_file = settings.processed_dir / "chunks.json"
    report_file = settings.processed_dir / "chunking_report.json"
    assert chunks_file.is_file()
    assert report_file.is_file()

    catalog = json.loads(settings.processed_catalog_file.read_text(encoding="utf-8"))
    chunks = json.loads(chunks_file.read_text(encoding="utf-8"))
    saved_report = json.loads(report_file.read_text(encoding="utf-8"))

    assert saved_report["total_chunks"] == 3000
    assert len(chunks) == len(catalog) == 3000
    seen_ids: set[str] = set()

    for chunk in chunks:
        cid = chunk["id"]
        assert cid.startswith(("m_", "tv_")), f"Invalid title_id prefix: {cid}"
        assert cid in catalog
        assert cid not in seen_ids
        seen_ids.add(cid)

        doc = chunk["document"]
        assert isinstance(doc, str) and len(doc) > 0
        record = catalog[cid]
        for label, key in (
            ("Mood", "mood"),
            ("Themes", "themes"),
            ("Intensity", "intensity"),
            ("Watch with", "watch_with"),
            ("Industry", "industry"),
            ("Creator", "director_or_creator"),
            ("Cast", "top_cast"),
        ):
            if record.get(key):
                assert f"{label}: {record[key]}." in doc

        meta = chunk["metadata"]
        assert meta["title_id"] == cid
        for k, v in meta.items():
            assert v is not None, f"None metadata for {cid}.{k}"
            assert isinstance(v, (str, int, float, bool)), f"Non-scalar metadata {k}={v!r}"

    assert seen_ids == set(catalog.keys())
