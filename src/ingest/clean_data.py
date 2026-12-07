"""Phase 1: Load and clean all sheets from data/movie_buddy_starter_3000.xlsx."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl

from src.app.config import get_settings

REQUIRED_SHEETS = (
    "Titles",
    "Where to watch",
    "Data dictionary",
    "Sources and credits",
)

CERT_ALIASES = {
    "U/A": "UA",
}

MULTI_VALUE_COLUMNS = (
    "genres",
    "keywords",
    "mood",
    "themes",
    "watch_with",
    "content_notes",
    "streaming_in",
)

URL_COLUMNS = (
    "watch_page_url",
    "poster_url",
    "tmdb_url",
    "imdb_url",
)


def clean_text(value: Any) -> str | None:
    """Collapse control chars / repeated whitespace and return None if empty."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text if text else None


def normalize_certification(value: Any) -> tuple[str, str | None]:
    """Normalize India certificate; empty becomes 'Unknown'. Returns (clean, reason)."""
    cleaned = clean_text(value)
    if cleaned is None:
        return "Unknown", "empty_to_unknown"
    raw_str = str(value)
    if cleaned in CERT_ALIASES:
        return CERT_ALIASES[cleaned], "alias_normalized"
    if raw_str != cleaned:
        return cleaned, "trimmed_whitespace"
    return cleaned, None


def clean_int(value: Any) -> int | None:
    """Parse integer safely; return None when missing."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return int(round(float(value)))


def clean_float(value: Any, decimals: int = 2) -> float | None:
    """Parse float safely rounded to decimals; return None when missing."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return round(float(value), decimals)


def clean_bool(value: Any) -> bool:
    """Parse workbook boolean flags strictly."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return False


def clean_date_str(value: Any) -> str | None:
    """Normalize date/datetime/string values to ISO YYYY-MM-DD."""
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    return clean_text(value)


def split_csv_list(text: str | None) -> list[str]:
    """Split comma-separated metadata into a deduplicated order-preserving list."""
    if not text:
        return []
    seen: set[str] = set()
    items: list[str] = []
    for part in text.split(","):
        cleaned = re.sub(r"\s+", " ", part).strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            items.append(cleaned)
    return items


def clean_url(value: Any) -> str | None:
    """Return validated https URL or None."""
    text = clean_text(value)
    if text is None:
        return None
    if text.startswith("http://") or text.startswith("https://"):
        return text
    return None


def _read_non_empty_rows(ws: Any) -> tuple[list[str], list[tuple[Any, ...]], int]:
    """Read header and non-empty rows from an openpyxl worksheet."""
    rows_iter = ws.iter_rows(values_only=True)
    raw_header = next(rows_iter)
    headers = [clean_text(h) or f"col_{idx}" for idx, h in enumerate(raw_header)]
    kept: list[tuple[Any, ...]] = []
    blank_dropped = 0
    for row in rows_iter:
        if any(cell is not None and str(cell).strip() != "" for cell in row):
            kept.append(row)
        else:
            blank_dropped += 1
    return headers, kept, blank_dropped


def _clean_generic_sheet(ws: Any) -> tuple[list[dict[str, Any]], int]:
    """Clean reference sheets such as Data dictionary and Sources and credits."""
    headers, rows, blank_dropped = _read_non_empty_rows(ws)
    records: list[dict[str, Any]] = []
    for row in rows:
        record = {
            headers[i]: clean_text(row[i] if i < len(row) else None)
            for i in range(len(headers))
        }
        records.append(record)
    return records, blank_dropped


def _clean_titles_sheet(ws: Any, stats: Counter[str]) -> list[dict[str, Any]]:
    """Clean and validate all rows from the Titles sheet."""
    headers, rows, blank_dropped = _read_non_empty_rows(ws)
    stats["titles_blank_rows_dropped"] = blank_dropped
    col_idx = {name: i for i, name in enumerate(headers)}

    seen_ids: set[str] = set()
    cleaned_titles: list[dict[str, Any]] = []

    for row in rows:
        def raw(col: str) -> Any:
            idx = col_idx.get(col)
            return row[idx] if idx is not None and idx < len(row) else None

        title_id = clean_text(raw("title_id"))
        if not title_id or title_id in seen_ids:
            stats["titles_invalid_or_duplicate_id_dropped"] += 1
            continue
        seen_ids.add(title_id)

        media_type = clean_text(raw("type")) or "Movie"
        release_year = clean_int(raw("release_year"))
        era = clean_text(raw("era"))
        if release_year is not None:
            computed_era = f"{(release_year // 10) * 10}s"
            if era != computed_era:
                era = computed_era
                stats["titles_era_recomputed"] += 1

        cert_clean, cert_reason = normalize_certification(raw("certification_in"))
        if cert_reason:
            stats[f"cert_{cert_reason}"] += 1

        # Track whitespace/control-char normalization across text fields
        text_fields = (
            "title",
            "original_title",
            "language",
            "industry",
            "origin_country",
            "length_bucket",
            "status",
            "genres",
            "keywords",
            "mood",
            "themes",
            "intensity",
            "watch_with",
            "content_notes",
            "hook",
            "overview",
            "director_or_creator",
            "top_cast",
            "streaming_in",
            "search_text",
        )
        cleaned_strings: dict[str, str | None] = {}
        for col in text_fields:
            orig = raw(col)
            cleaned = clean_text(orig)
            if isinstance(orig, str) and cleaned is not None and orig != cleaned:
                stats["titles_whitespace_normalized_fields"] += 1
            cleaned_strings[col] = cleaned

        runtime_min = clean_int(raw("runtime_min"))
        if runtime_min is not None and runtime_min <= 0:
            runtime_min = None
            stats["titles_invalid_runtime_cleared"] += 1

        is_series = media_type.lower() == "series"
        seasons = clean_int(raw("seasons")) if is_series else None
        episodes = clean_int(raw("episodes")) if is_series else None
        binge_hours = clean_float(raw("binge_hours")) if is_series else None
        status = cleaned_strings["status"] if is_series else None

        rating = clean_float(raw("rating"), decimals=1)
        vote_count = clean_int(raw("vote_count"))
        if vote_count == 0 and rating is not None:
            rating = None
            stats["titles_zero_vote_rating_cleared"] += 1

        record: dict[str, Any] = {
            "title_id": title_id,
            "type": media_type,
            "title": cleaned_strings["title"],
            "original_title": cleaned_strings["original_title"] or cleaned_strings["title"],
            "language": cleaned_strings["language"],
            "industry": cleaned_strings["industry"],
            "origin_country": cleaned_strings["origin_country"],
            "release_year": release_year,
            "era": era,
            "runtime_min": runtime_min,
            "length_bucket": cleaned_strings["length_bucket"],
            "seasons": seasons,
            "episodes": episodes,
            "binge_hours": binge_hours,
            "status": status,
            "certification_in": cert_clean,
            "genres": cleaned_strings["genres"],
            "keywords": cleaned_strings["keywords"],
            "mood": cleaned_strings["mood"],
            "themes": cleaned_strings["themes"],
            "intensity": cleaned_strings["intensity"],
            "watch_with": cleaned_strings["watch_with"],
            "content_notes": cleaned_strings["content_notes"],
            "hook": cleaned_strings["hook"],
            "overview": cleaned_strings["overview"],
            "director_or_creator": cleaned_strings["director_or_creator"],
            "top_cast": cleaned_strings["top_cast"],
            "rating": rating,
            "vote_count": vote_count,
            "popularity": clean_float(raw("popularity"), decimals=2),
            "streaming_in": cleaned_strings["streaming_in"],
            "free_to_watch": clean_bool(raw("free_to_watch")),
            "has_plot": clean_bool(raw("has_plot")),
            "search_text": cleaned_strings["search_text"],
            "data_as_of": clean_date_str(raw("data_as_of")),
        }

        for url_col in URL_COLUMNS:
            raw_url = raw(url_col)
            validated_url = clean_url(raw_url)
            if raw_url is not None and str(raw_url).strip() and validated_url is None:
                stats[f"invalid_url_dropped:{url_col}"] += 1
            record[url_col] = validated_url

        for multi_col in MULTI_VALUE_COLUMNS:
            record[f"{multi_col}_list"] = split_csv_list(record[multi_col])

        cleaned_titles.append(record)

    return cleaned_titles


def _clean_where_to_watch_sheet(
    ws: Any, valid_title_ids: set[str], stats: Counter[str]
) -> list[dict[str, Any]]:
    """Clean, filter to India ('IN'), and deduplicate Where to watch rows."""
    headers, rows, blank_dropped = _read_non_empty_rows(ws)
    stats["watch_blank_rows_dropped"] = blank_dropped
    col_idx = {name: i for i, name in enumerate(headers)}

    seen_keys: set[tuple[str, str, str, str, str]] = set()
    cleaned_rows: list[dict[str, Any]] = []

    for row in rows:
        def raw(col: str) -> Any:
            idx = col_idx.get(col)
            return row[idx] if idx is not None and idx < len(row) else None

        title_id = clean_text(raw("title_id"))
        if not title_id or title_id not in valid_title_ids:
            stats["watch_orphan_rows_dropped"] += 1
            continue

        region = (clean_text(raw("region")) or "IN").upper()
        if region != "IN":
            stats["watch_non_in_rows_dropped"] += 1
            continue

        platform = clean_text(raw("platform"))
        platform_group = clean_text(raw("platform_group")) or platform
        access_type = clean_text(raw("access_type"))
        if not platform_group or not access_type:
            stats["watch_incomplete_rows_dropped"] += 1
            continue

        dedup_key = (title_id, platform or platform_group, platform_group, access_type, region)
        if dedup_key in seen_keys:
            stats["watch_duplicate_rows_dropped"] += 1
            continue
        seen_keys.add(dedup_key)

        cleaned_rows.append(
            {
                "title_id": title_id,
                "title": clean_text(raw("title")),
                "platform": platform or platform_group,
                "platform_group": platform_group,
                "access_type": access_type,
                "region": region,
                "as_of": clean_date_str(raw("as_of")),
            }
        )

    return cleaned_rows


def _write_json(path: Path, payload: Any) -> None:
    """Write formatted UTF-8 JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def run_cleaning_pipeline(
    source_xlsx: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Load all 4 workbook sheets, clean anomalies, join catalog, and write to data/processed."""
    settings = get_settings()
    xlsx_path = source_xlsx or settings.data_file
    out_dir = output_dir or settings.processed_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        missing = [s for s in REQUIRED_SHEETS if s not in wb.sheetnames]
        if missing:
            raise ValueError(f"Workbook missing required sheets: {missing}")

        stats: Counter[str] = Counter()
        titles = _clean_titles_sheet(wb["Titles"], stats)
        valid_ids = {t["title_id"] for t in titles}

        where_to_watch = _clean_where_to_watch_sheet(wb["Where to watch"], valid_ids, stats)
        data_dictionary, dd_blanks = _clean_generic_sheet(wb["Data dictionary"])
        sources_credits, sc_blanks = _clean_generic_sheet(wb["Sources and credits"])
        stats["data_dictionary_blank_rows_dropped"] = dd_blanks
        stats["sources_credits_blank_rows_dropped"] = sc_blanks
    finally:
        wb.close()

    # Join Where to watch onto Titles in catalog.json
    watch_by_tid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for w in where_to_watch:
        watch_by_tid[w["title_id"]].append(
            {
                "platform": w["platform"],
                "platform_group": w["platform_group"],
                "access_type": w["access_type"],
                "region": w["region"],
                "as_of": w["as_of"],
            }
        )

    catalog: dict[str, dict[str, Any]] = {}
    for title in titles:
        tid = title["title_id"]
        watch_entries = watch_by_tid.get(tid, [])
        has_free_entry = any(
            entry["access_type"] in {"Free", "Free with ads"} for entry in watch_entries
        )
        if title["free_to_watch"] != has_free_entry:
            title["free_to_watch"] = has_free_entry
            stats["titles_free_to_watch_synced"] += 1

        platform_groups = list(dict.fromkeys(e["platform_group"] for e in watch_entries))
        as_of_dates = sorted({e["as_of"] for e in watch_entries if e["as_of"]})

        joined = dict(title)
        joined["where_to_watch"] = watch_entries
        joined["platform_groups"] = platform_groups
        joined["availability_as_of"] = as_of_dates[-1] if as_of_dates else title["data_as_of"]
        catalog[tid] = joined

    report = {
        "source_file": str(xlsx_path),
        "output_dir": str(out_dir),
        "sheets_loaded": list(REQUIRED_SHEETS),
        "counts": {
            "titles": len(titles),
            "movies": sum(1 for t in titles if t["type"] == "Movie"),
            "series": sum(1 for t in titles if t["type"] == "Series"),
            "where_to_watch": len(where_to_watch),
            "data_dictionary": len(data_dictionary),
            "sources_and_credits": len(sources_credits),
            "titles_with_unknown_cert": sum(
                1 for t in titles if t["certification_in"] == "Unknown"
            ),
            "titles_free_to_watch": sum(1 for t in titles if t["free_to_watch"]),
        },
        "cleaning_actions": dict(sorted(stats.items())),
    }

    _write_json(out_dir / "titles_clean.json", titles)
    _write_json(out_dir / "where_to_watch_clean.json", where_to_watch)
    _write_json(out_dir / "data_dictionary.json", data_dictionary)
    _write_json(out_dir / "sources_and_credits.json", sources_credits)
    _write_json(out_dir / "catalog.json", catalog)
    _write_json(out_dir / "cleaning_report.json", report)

    return report


def main() -> None:
    report = run_cleaning_pipeline()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
