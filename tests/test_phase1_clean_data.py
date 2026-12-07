"""Phase 1 data loading and cleaning verification tests."""

import json

from src.app.config import get_settings
from src.ingest.clean_data import run_cleaning_pipeline


def test_phase1_loads_all_sheets_and_cleans_data() -> None:
    settings = get_settings()
    report = run_cleaning_pipeline(
        source_xlsx=settings.data_file,
        output_dir=settings.processed_dir,
    )

    assert report["sheets_loaded"] == [
        "Titles",
        "Where to watch",
        "Data dictionary",
        "Sources and credits",
    ]
    assert report["counts"]["titles"] == 3000
    assert report["counts"]["movies"] == 2477
    assert report["counts"]["series"] == 523
    assert report["counts"]["where_to_watch"] == 8886
    assert report["counts"]["data_dictionary"] == 46
    assert report["counts"]["sources_and_credits"] == 5
    assert report["counts"]["titles_with_unknown_cert"] == 1226

    # Check output files exist in data/processed
    expected_files = [
        "titles_clean.json",
        "where_to_watch_clean.json",
        "data_dictionary.json",
        "sources_and_credits.json",
        "catalog.json",
        "cleaning_report.json",
    ]
    for name in expected_files:
        assert (settings.processed_dir / name).is_file(), f"Missing {name}"

    catalog = json.loads((settings.processed_dir / "catalog.json").read_text(encoding="utf-8"))
    assert len(catalog) == 3000

    for tid, record in catalog.items():
        cert = record["certification_in"]
        assert cert and cert == cert.strip()
        assert cert != "U/A"
        assert cert != "UA "
        for text_col in ("title", "overview", "search_text", "hook"):
            val = record[text_col]
            if val is not None:
                assert "  " not in val
                assert "\n" not in val and "\r" not in val and "\t" not in val
        assert len(record["where_to_watch"]) >= 1, f"{tid} has no where_to_watch rows"
        assert record["tmdb_url"] and record["tmdb_url"].startswith("https://")
