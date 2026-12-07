"""Phase 2: Build 1-title = 1-enriched-atomic-chunk documents from data/processed/catalog.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.app.config import get_settings

ENRICHMENT_FIELDS: tuple[tuple[str, str], ...] = (
    ("Mood", "mood"),
    ("Themes", "themes"),
    ("Intensity", "intensity"),
    ("Watch with", "watch_with"),
    ("Industry", "industry"),
    ("Creator", "director_or_creator"),
    ("Cast", "top_cast"),
)

SCALAR_METADATA_KEYS: tuple[str, ...] = (
    "title_id",
    "type",
    "title",
    "language",
    "industry",
    "release_year",
    "era",
    "runtime_min",
    "length_bucket",
    "seasons",
    "binge_hours",
    "certification_in",
    "intensity",
    "free_to_watch",
    "rating",
    "vote_count",
    "popularity",
    "has_plot",
)


def build_enriched_document(record: dict[str, Any]) -> str:
    """Combine search_text with non-null vibe and entity fields for 1-chunk-per-title embedding."""
    parts: list[str] = []
    base = (record.get("search_text") or "").strip()
    if base:
        parts.append(base)
    for label, key in ENRICHMENT_FIELDS:
        val = record.get(key)
        if val is not None and str(val).strip():
            parts.append(f"{label}: {str(val).strip()}.")
    return " ".join(parts)


def build_scalar_metadata(record: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Extract ChromaDB-safe scalar metadata (str, int, float, bool), omitting None values."""
    metadata: dict[str, str | int | float | bool] = {}
    for key in SCALAR_METADATA_KEYS:
        val = record.get(key)
        if val is None:
            continue
        if isinstance(val, (bool, int, float, str)):
            metadata[key] = val
    return metadata


def _percentile(sorted_vals: list[int], pct: float) -> int:
    """Return value at given percentile (0.0 - 1.0) from a sorted list."""
    if not sorted_vals:
        return 0
    idx = min(int(len(sorted_vals) * pct), len(sorted_vals) - 1)
    return sorted_vals[idx]


def run_chunking_pipeline(
    catalog_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate enriched atomic chunks from catalog.json and save to data/processed/."""
    settings = get_settings()
    cat_file = catalog_path or settings.processed_catalog_file
    out_dir = output_dir or settings.processed_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    catalog: dict[str, dict[str, Any]] = json.loads(cat_file.read_text(encoding="utf-8"))

    chunks: list[dict[str, Any]] = []
    word_counts: list[int] = []
    char_counts: list[int] = []

    for title_id, record in catalog.items():
        document = build_enriched_document(record)
        metadata = build_scalar_metadata(record)
        words = len(document.split())
        chars = len(document)
        word_counts.append(words)
        char_counts.append(chars)
        chunks.append(
            {
                "id": title_id,
                "document": document,
                "metadata": metadata,
                "word_count": words,
                "char_count": chars,
            }
        )

    word_counts.sort()
    char_counts.sort()

    report = {
        "source_catalog": str(cat_file),
        "output_chunks_file": str(out_dir / "chunks.json"),
        "strategy": "1 Title = 1 Enriched Atomic Chunk (search_text + vibe/entity suffix)",
        "total_chunks": len(chunks),
        "word_count_stats": {
            "min": word_counts[0] if word_counts else 0,
            "p50": _percentile(word_counts, 0.50),
            "p95": _percentile(word_counts, 0.95),
            "p99": _percentile(word_counts, 0.99),
            "max": word_counts[-1] if word_counts else 0,
        },
        "char_count_stats": {
            "min": char_counts[0] if char_counts else 0,
            "p50": _percentile(char_counts, 0.50),
            "p95": _percentile(char_counts, 0.95),
            "p99": _percentile(char_counts, 0.99),
            "max": char_counts[-1] if char_counts else 0,
        },
    }

    (out_dir / "chunks.json").write_text(
        json.dumps(chunks, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "chunking_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return report


def main() -> None:
    report = run_chunking_pipeline()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
