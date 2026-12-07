"""Phase 4: Deterministic (no-LLM) hybrid retrieval over ChromaDB and catalog.json."""

from __future__ import annotations

import json
import math
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings

from src.app.config import Settings, get_settings

if TYPE_CHECKING:
    from fastembed import TextEmbedding

LANGUAGE_ALIASES: dict[str, str] = {
    "kannada": "Kannada",
    "sandalwood": "Kannada",
    "hindi": "Hindi",
    "bollywood": "Hindi",
    "tamil": "Tamil",
    "kollywood": "Tamil",
    "telugu": "Telugu",
    "tollywood": "Telugu",
    "malayalam": "Malayalam",
    "mollywood": "Malayalam",
    "english": "English",
    "hollywood": "English",
    "korean": "Korean",
    "kdrama": "Korean",
    "k-drama": "Korean",
    "japanese": "Japanese",
    "anime": "Japanese",
    "spanish": "Spanish",
    "french": "French",
}

PLATFORM_ALIASES: dict[str, str] = {
    "netflix": "Netflix",
    "amazon prime video": "Amazon Prime Video",
    "prime video": "Amazon Prime Video",
    "amazon prime": "Amazon Prime Video",
    "prime": "Amazon Prime Video",
    "jiohotstar": "JioHotstar",
    "jio hotstar": "JioHotstar",
    "disney+ hotstar": "JioHotstar",
    "disney hotstar": "JioHotstar",
    "hotstar": "JioHotstar",
    "zee5": "ZEE5",
    "zee 5": "ZEE5",
    "sonyliv": "SonyLIV",
    "sony liv": "SonyLIV",
    "youtube": "YouTube",
    "mx player": "MX Player",
    "sun nxt": "Sun NXT",
    "aha": "aha",
    "mubi": "MUBI",
    "crunchyroll": "Crunchyroll",
    "lionsgate play": "Lionsgate Play",
    "lionsgate": "Lionsgate Play",
    "manoramamax": "ManoramaMAX",
    "manorama max": "ManoramaMAX",
    "shemaroome": "ShemarooMe",
    "shemaroo": "ShemarooMe",
    "vi movies and tv": "Vi Movies and TV",
    "apple tv+": "Apple TV",
    "apple tv": "Apple TV",
    "google play movies": "Google Play Movies",
    "google play": "Google Play Movies",
    "hungama play": "Hungama Play",
    "hungama": "Hungama Play",
    "amazon (rent or buy)": "Amazon (rent or buy)",
    "prime video add on": "Prime Video add on",
    "apple tv add on": "Apple TV add on",
}

AVOID_NOTE_ALIASES: dict[str, str] = {
    "violence": "Violence",
    "violent": "Violence",
    "gore": "Gore",
    "blood": "Gore",
    "gory": "Gore",
    "drugs": "Drugs",
    "drug": "Drugs",
    "sexual content": "Sexual content",
    "sexual": "Sexual content",
    "nudity": "Sexual content",
    "sex": "Sexual content",
    "suicide or self harm": "Suicide or self harm",
    "suicide": "Suicide or self harm",
    "self harm": "Suicide or self harm",
    "self-harm": "Suicide or self harm",
    "adults only": "Adults only (A)",
    "adult content": "Adults only (A)",
    "18+": "Adults only (A)",
}

WATCH_WITH_ALIASES: dict[str, str] = {
    "family": "Family",
    "parents": "Family",
    "friends": "Friends",
    "buddies": "Friends",
    "date": "Date",
    "partner": "Date",
    "girlfriend": "Date",
    "boyfriend": "Date",
    "alone": "Alone",
    "solo": "Alone",
    "myself": "Alone",
}

FREE_ACCESS_TYPES = {"Free", "Free with ads"}
SAFE_FAMILY_CERTS = ["U"]


@dataclass
class ParsedQuery:
    """Structured filters and semantic vibe extracted deterministically from a user query."""

    raw_query: str
    vibe_query: str
    media_type: str | None = None
    languages: list[str] = field(default_factory=list)
    era: str | None = None
    min_year: int | None = None
    max_year: int | None = None
    max_runtime_min: int | None = None
    min_runtime_min: int | None = None
    free_to_watch: bool | None = None
    platform_groups: list[str] = field(default_factory=list)
    access_types: list[str] = field(default_factory=list)
    intensity: str | None = None
    certifications: list[str] = field(default_factory=list)
    watch_with: str | None = None
    avoid_notes: list[str] = field(default_factory=list)
    similar_to_title: str | None = None

    def active_filter_labels(self) -> list[str]:
        """Return human-readable descriptions of every active hard constraint."""
        labels: list[str] = []
        if self.media_type:
            labels.append(f"type={self.media_type}")
        if self.languages:
            labels.append(f"language={'/'.join(self.languages)}")
        if self.era:
            labels.append(f"era={self.era}")
        if self.min_year is not None:
            labels.append(f"release_year>={self.min_year}")
        if self.max_year is not None:
            labels.append(f"release_year<={self.max_year}")
        if self.max_runtime_min is not None:
            labels.append(f"runtime<={self.max_runtime_min}m")
        if self.min_runtime_min is not None:
            labels.append(f"runtime>={self.min_runtime_min}m")
        if self.free_to_watch is True:
            labels.append("free_to_watch")
        if self.platform_groups:
            labels.append(f"platform={'/'.join(self.platform_groups)}")
        if self.access_types:
            labels.append(f"access={'/'.join(self.access_types)}")
        if self.intensity:
            labels.append(f"intensity={self.intensity}")
        if self.certifications:
            labels.append(f"certification={'/'.join(self.certifications)}")
        if self.watch_with:
            labels.append(f"watch_with={self.watch_with}")
        if self.avoid_notes:
            labels.append(f"avoid={'/'.join(self.avoid_notes)}")
        return labels


@dataclass
class ScoredPick:
    """Retrieved title record hydrated from catalog.json with ranking scores."""

    title_id: str
    title: str
    type: str
    release_year: int | None
    language: str | None
    runtime_min: int | None
    seasons: int | None
    episodes: int | None
    certification_in: str
    intensity: str | None
    rating: float | None
    vote_count: int | None
    free_to_watch: bool
    hook: str | None
    overview: str | None
    genres: str | None
    mood: str | None
    themes: str | None
    watch_with: str | None
    where_to_watch: list[dict[str, Any]]
    availability_as_of: str | None
    tmdb_url: str | None
    imdb_url: str | None
    poster_url: str | None
    watch_page_url: str | None
    semantic_score: float
    composite_score: float


@dataclass
class RetrievalResult:
    """Output of Phase 4 retrieval including picks or zero-match relaxation guidance."""

    query: str
    parsed: ParsedQuery
    matched: bool
    picks: list[ScoredPick]
    total_candidates: int
    anchor_title: str | None = None
    anchor_title_id: str | None = None
    anchor_not_found: bool = False
    message: str = ""
    relaxation_suggestions: list[dict[str, Any]] = field(default_factory=list)


def _strip_phrase(text: str, pattern: str) -> str:
    return re.sub(pattern, " ", text, flags=re.IGNORECASE)


def parse_query(raw_query: str) -> ParsedQuery:
    """Parse natural-language vibe and structured filters without an LLM."""
    q = re.sub(r"\s+", " ", raw_query).strip()
    parsed = ParsedQuery(raw_query=raw_query, vibe_query=q)
    work = q

    # 1. "More like <title>" / "similar to <title>"
    sim_match = re.search(
        r"\b(?:more\s+like|similar\s+to|movies\s+like|series\s+like|shows\s+like)\s+['\"]?([^,.;?!'\"]+?)['\"]?(?=$|\s+(?:but|in|on|under|with|for|without|no)\b|[.,?!])",
        work,
        flags=re.IGNORECASE,
    )
    if sim_match:
        candidate = sim_match.group(1).strip()
        if candidate:
            parsed.similar_to_title = candidate
            work = (work[: sim_match.start()] + " " + work[sim_match.end() :]).strip()

    # 2. Media type
    if re.search(r"\b(series|tv\s+shows?|tv\s+series|shows|kdrama|k-drama|episodes?|seasons?)\b", work, re.I):
        parsed.media_type = "Series"
    elif re.search(r"\b(movies?|films?)\b", work, re.I):
        parsed.media_type = "Movie"

    # 3. Languages & industry aliases
    found_langs: list[str] = []
    for alias, lang in LANGUAGE_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", work, re.I):
            if lang not in found_langs:
                found_langs.append(lang)
            if alias in {"kdrama", "k-drama"} and parsed.media_type is None:
                parsed.media_type = "Series"
            work = _strip_phrase(work, rf"\b{re.escape(alias)}\b")
    parsed.languages = found_langs

    # 4. Era & release year bounds
    era_match = re.search(r"\b(19[3-9]0|20[0-2]0)s\b|\b([3-9]0|00|10|20)s\b", work, re.I)
    if era_match:
        full_dec = era_match.group(1)
        short_dec = era_match.group(2)
        if full_dec:
            parsed.era = f"{full_dec}s"
        elif short_dec:
            prefix = "20" if short_dec in {"00", "10", "20"} else "19"
            parsed.era = f"{prefix}{short_dec}s"
        work = (work[: era_match.start()] + " " + work[era_match.end() :]).strip()

    after_match = re.search(r"\b(?:after|since|post|from)\s+(19\d{2}|20\d{2})\b", work, re.I)
    if after_match:
        yr = int(after_match.group(1))
        parsed.min_year = yr + 1 if re.search(r"\bafter\b", after_match.group(0), re.I) else yr
        work = (work[: after_match.start()] + " " + work[after_match.end() :]).strip()

    before_match = re.search(r"\b(?:before|pre[-\s]?)(19\d{2}|20\d{2})\b", work, re.I)
    if before_match:
        parsed.max_year = int(before_match.group(1)) - 1
        work = (work[: before_match.start()] + " " + work[before_match.end() :]).strip()

    exact_yr_match = re.search(r"\b(?:in|year)\s+(19\d{2}|20\d{2})\b", work, re.I)
    if exact_yr_match and parsed.min_year is None and parsed.max_year is None:
        yr = int(exact_yr_match.group(1))
        parsed.min_year = yr
        parsed.max_year = yr
        work = (work[: exact_yr_match.start()] + " " + work[exact_yr_match.end() :]).strip()

    # 5. Runtime bounds
    rt_under = re.search(
        r"\b(?:under|below|less\s+than|within|up\s+to|max)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b",
        work,
        re.I,
    )
    if rt_under:
        val = float(rt_under.group(1))
        unit = rt_under.group(2).lower()
        mins = int(round(val * 60)) if unit.startswith("h") else int(round(val))
        is_strict = bool(re.match(r"^(?:under|below|less\s+than)\b", rt_under.group(0), re.I))
        parsed.max_runtime_min = max(1, mins - 1) if is_strict else mins
        work = (work[: rt_under.start()] + " " + work[rt_under.end() :]).strip()
    elif re.search(r"\bshort\s+episodes?\b", work, re.I):
        parsed.max_runtime_min = 30
        if parsed.media_type is None:
            parsed.media_type = "Series"
    elif re.search(r"\bshort\s+(?:movie|film)\b", work, re.I):
        parsed.max_runtime_min = 95

    rt_over = re.search(
        r"\b(?:over|above|more\s+than|at\s+least)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b",
        work,
        re.I,
    )
    if rt_over:
        val = float(rt_over.group(1))
        unit = rt_over.group(2).lower()
        mins = int(round(val * 60)) if unit.startswith("h") else int(round(val))
        is_strict = bool(re.match(r"^(?:over|above|more\s+than)\b", rt_over.group(0), re.I))
        parsed.min_runtime_min = mins + 1 if is_strict else mins
        work = (work[: rt_over.start()] + " " + work[rt_over.end() :]).strip()

    # 6. Content avoidance ("no violence, no gore", "without suicide")
    avoid_section = re.search(
        r"\b(?:no|without|avoid(?:ing)?)\s+([a-z0-9,\s/+-]+?)(?=$|[.;?!]|\b(?:on|under|in|for|with)\b)",
        work,
        re.I,
    )
    avoid_list: list[str] = []
    if avoid_section:
        phrase = avoid_section.group(1).lower()
        matched_any = False
        for alias, note in AVOID_NOTE_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", phrase, re.I):
                matched_any = True
                if note not in avoid_list:
                    avoid_list.append(note)
        if matched_any:
            work = (work[: avoid_section.start()] + " " + work[avoid_section.end() :]).strip()
    parsed.avoid_notes = avoid_list

    # 7. Free-to-watch & platforms
    if re.search(r"\b(?:free\s+to\s+watch|watch\s+for\s+free|for\s+free|free|no\s+subscription)\b", work, re.I):
        parsed.free_to_watch = True
        parsed.access_types = sorted(FREE_ACCESS_TYPES)
        work = _strip_phrase(work, r"\b(?:free\s+to\s+watch|watch\s+for\s+free|for\s+free|free|no\s+subscription)\b")

    if re.search(r"\bsubscription\b", work, re.I) and "Subscription" not in parsed.access_types:
        parsed.access_types.append("Subscription")
        work = _strip_phrase(work, r"\bsubscription\b")

    found_platforms: list[str] = []
    for alias in sorted(PLATFORM_ALIASES, key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", work, re.I):
            pg = PLATFORM_ALIASES[alias]
            if pg not in found_platforms:
                found_platforms.append(pg)
            work = _strip_phrase(work, rf"(?<!\w){re.escape(alias)}(?!\w)")
    parsed.platform_groups = found_platforms

    # 8. Intensity
    if re.search(r"\b(?:light|lighthearted|light-hearted|breezy|easy\s+watch|chill)\b", work, re.I):
        parsed.intensity = "Light"
    elif re.search(r"\b(?:heavy|intense|gritty|brutal)\b", work, re.I):
        parsed.intensity = "Heavy"

    # 9. Certification
    if re.search(r"\b(?:u-rated|u\s+rated|kids[\s-]+safe|for\s+kids|children)\b", work, re.I):
        parsed.certifications = list(SAFE_FAMILY_CERTS)
        work = _strip_phrase(work, r"\b(?:u-rated|u\s+rated|kids[\s-]+safe|for\s+kids|children)\b")
    elif re.search(r"\b(?:u/a|ua)[\s-]*rated\b", work, re.I):
        parsed.certifications = ["UA", "U/A 7+", "U/A 13+", "U/A 16+"]
    elif re.search(r"\b(?:a-rated|a\s+rated)\b", work, re.I):
        parsed.certifications = ["A"]

    # 10. Watch with
    for alias, target in WATCH_WITH_ALIASES.items():
        if re.search(rf"\b(?:with\s+(?:my\s+|the\s+)?)?{re.escape(alias)}\b", work, re.I):
            if alias in {"family", "friends", "date", "alone", "solo", "parents", "partner", "girlfriend", "boyfriend", "buddies", "myself"}:
                parsed.watch_with = target
                break

    # 11. Residual vibe text cleanup
    vibe = _strip_phrase(work, r"\b(?:something|recommend|suggest|give\s+me|find\s+me|movies?|films?|series|shows?|to\s+watch|on|or|and|with|under|for|in)\b")
    vibe = re.sub(r"[,.;?!]+", " ", vibe)
    vibe = re.sub(r"\s+", " ", vibe).strip()
    parsed.vibe_query = vibe if vibe else q
    return parsed


def _build_chroma_where(parsed: ParsedQuery) -> dict[str, Any] | None:
    """Build ChromaDB scalar metadata filter dict from ParsedQuery."""
    clauses: list[dict[str, Any]] = []

    if parsed.media_type:
        clauses.append({"type": {"$eq": parsed.media_type}})
    if len(parsed.languages) == 1:
        clauses.append({"language": {"$eq": parsed.languages[0]}})
    elif len(parsed.languages) > 1:
        clauses.append({"language": {"$in": parsed.languages}})
    if parsed.era:
        clauses.append({"era": {"$eq": parsed.era}})
    if parsed.min_year is not None:
        clauses.append({"release_year": {"$gte": parsed.min_year}})
    if parsed.max_year is not None:
        clauses.append({"release_year": {"$lte": parsed.max_year}})
    if parsed.max_runtime_min is not None:
        clauses.append({"runtime_min": {"$lte": parsed.max_runtime_min}})
    if parsed.min_runtime_min is not None:
        clauses.append({"runtime_min": {"$gte": parsed.min_runtime_min}})
    if parsed.free_to_watch is True:
        clauses.append({"free_to_watch": {"$eq": True}})
    if parsed.intensity:
        clauses.append({"intensity": {"$eq": parsed.intensity}})
    if len(parsed.certifications) == 1:
        clauses.append({"certification_in": {"$eq": parsed.certifications[0]}})
    elif len(parsed.certifications) > 1:
        clauses.append({"certification_in": {"$in": parsed.certifications}})

    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _matches_all_filters(
    record: dict[str, Any],
    parsed: ParsedQuery,
    ignore_field: str | None = None,
) -> bool:
    """Evaluate every constraint cleanly against a full catalog.json record."""
    if ignore_field != "media_type" and parsed.media_type:
        if record.get("type") != parsed.media_type:
            return False

    if ignore_field != "languages" and parsed.languages:
        if record.get("language") not in parsed.languages:
            return False

    if ignore_field != "era" and parsed.era:
        if record.get("era") != parsed.era:
            return False

    yr = record.get("release_year")
    if ignore_field != "min_year" and parsed.min_year is not None:
        if yr is None or yr < parsed.min_year:
            return False
    if ignore_field != "max_year" and parsed.max_year is not None:
        if yr is None or yr > parsed.max_year:
            return False

    rt = record.get("runtime_min")
    if ignore_field != "max_runtime_min" and parsed.max_runtime_min is not None:
        if rt is None or rt > parsed.max_runtime_min:
            return False
    if ignore_field != "min_runtime_min" and parsed.min_runtime_min is not None:
        if rt is None or rt < parsed.min_runtime_min:
            return False

    if ignore_field != "free_to_watch" and parsed.free_to_watch is True:
        if not record.get("free_to_watch"):
            return False

    if ignore_field != "intensity" and parsed.intensity:
        if record.get("intensity") != parsed.intensity:
            return False

    if ignore_field != "certifications" and parsed.certifications:
        cert = record.get("certification_in")
        if cert == "Unknown" or cert not in parsed.certifications:
            return False

    if ignore_field != "watch_with" and parsed.watch_with:
        ww = record.get("watch_with_list") or []
        if parsed.watch_with not in ww and "Anyone" not in ww:
            return False

    if ignore_field != "avoid_notes" and parsed.avoid_notes:
        notes = set(record.get("content_notes_list") or [])
        if notes.intersection(parsed.avoid_notes):
            return False

    check_platform = ignore_field != "platform_groups" and bool(parsed.platform_groups)
    check_access = ignore_field != "access_types" and bool(parsed.access_types)
    if check_platform or check_access:
        watch_rows = record.get("where_to_watch") or []
        allowed_pgs = set(parsed.platform_groups) if check_platform else None
        allowed_acc = set(parsed.access_types) if check_access else None
        ok = any(
            (allowed_pgs is None or row.get("platform_group") in allowed_pgs)
            and (allowed_acc is None or row.get("access_type") in allowed_acc)
            for row in watch_rows
        )
        if not ok:
            return False

    return True


def _compute_composite_score(semantic_sim: float, record: dict[str, Any]) -> float:
    """Blend cosine similarity with TMDB rating and log-normalized vote_count."""
    rating = record.get("rating")
    rating_norm = (float(rating) / 10.0) if rating is not None else 0.5
    votes = record.get("vote_count") or 0
    vote_norm = min(1.0, math.log1p(max(0, int(votes))) / math.log1p(30000))
    return round(0.65 * semantic_sim + 0.25 * rating_norm + 0.10 * vote_norm, 4)


def _to_scored_pick(
    record: dict[str, Any],
    semantic_score: float,
    composite_score: float,
) -> ScoredPick:
    return ScoredPick(
        title_id=record["title_id"],
        title=record["title"],
        type=record["type"],
        release_year=record.get("release_year"),
        language=record.get("language"),
        runtime_min=record.get("runtime_min"),
        seasons=record.get("seasons"),
        episodes=record.get("episodes"),
        certification_in=record["certification_in"],
        intensity=record.get("intensity"),
        rating=record.get("rating"),
        vote_count=record.get("vote_count"),
        free_to_watch=bool(record.get("free_to_watch")),
        hook=record.get("hook"),
        overview=record.get("overview"),
        genres=record.get("genres"),
        mood=record.get("mood"),
        themes=record.get("themes"),
        watch_with=record.get("watch_with"),
        where_to_watch=record.get("where_to_watch", []),
        availability_as_of=record.get("availability_as_of"),
        tmdb_url=record.get("tmdb_url"),
        imdb_url=record.get("imdb_url"),
        poster_url=record.get("poster_url"),
        watch_page_url=record.get("watch_page_url"),
        semantic_score=round(semantic_score, 4),
        composite_score=composite_score,
    )


class MovieBuddyRetriever:
    """Deterministic hybrid retriever over ChromaDB (data/chroma) and catalog.json."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.catalog: dict[str, dict[str, Any]] = json.loads(
            self.settings.processed_catalog_file.read_text(encoding="utf-8")
        )
        self._embedder: TextEmbedding | None = None
        self._embedder_lock = threading.Lock()

        self.client = chromadb.PersistentClient(
            path=str(self.settings.chroma_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_collection(name=self.settings.chroma_collection)

    def _get_embedder(self) -> TextEmbedding:
        if self._embedder is None:
            with self._embedder_lock:
                if self._embedder is None:
                    from src.ingest.build_index import load_embedder

                    self._embedder = load_embedder(
                        model_name=self.settings.embedding_model,
                        cache_dir=self.settings.model_cache_dir,
                    )
                    _ = next(self._embedder.embed(["warmup"])).tolist()
        if self._embedder is None:
            raise RuntimeError("Embedding model failed to initialize")
        return self._embedder

    def _resolve_anchor(self, title_query: str) -> dict[str, Any] | None:
        """Resolve 'more like <title>' deterministically (disambiguating duplicate names by popularity)."""
        needle = re.sub(r"\s+", " ", title_query).strip().lower()
        exact = [
            rec
            for rec in self.catalog.values()
            if (rec.get("title") or "").strip().lower() == needle
            or (rec.get("original_title") or "").strip().lower() == needle
        ]
        if exact:
            exact.sort(
                key=lambda r: (r.get("popularity") or 0.0, r.get("vote_count") or 0),
                reverse=True,
            )
            return exact[0]

        partial = [
            rec
            for rec in self.catalog.values()
            if needle in (rec.get("title") or "").lower()
            or needle in (rec.get("original_title") or "").lower()
        ]
        if partial:
            partial.sort(
                key=lambda r: (r.get("popularity") or 0.0, r.get("vote_count") or 0),
                reverse=True,
            )
            return partial[0]
        return None

    def _diagnose_relaxations(self, parsed: ParsedQuery) -> list[dict[str, Any]]:
        """Identify which single filter relaxation unlocks matching titles."""
        active_fields: list[tuple[str, str]] = []
        if parsed.free_to_watch is True:
            active_fields.append(("free_to_watch", "free to watch"))
        if parsed.platform_groups:
            active_fields.append(("platform_groups", f"platform ({'/'.join(parsed.platform_groups)})"))
        if parsed.max_runtime_min is not None:
            active_fields.append(("max_runtime_min", f"runtime <= {parsed.max_runtime_min} min"))
        if parsed.min_runtime_min is not None:
            active_fields.append(("min_runtime_min", f"runtime >= {parsed.min_runtime_min} min"))
        if parsed.era:
            active_fields.append(("era", f"era ({parsed.era})"))
        if parsed.min_year is not None:
            active_fields.append(("min_year", f"year >= {parsed.min_year}"))
        if parsed.max_year is not None:
            active_fields.append(("max_year", f"year <= {parsed.max_year}"))
        if parsed.languages:
            active_fields.append(("languages", f"language ({'/'.join(parsed.languages)})"))
        if parsed.media_type:
            active_fields.append(("media_type", f"type ({parsed.media_type})"))
        if parsed.intensity:
            active_fields.append(("intensity", f"intensity ({parsed.intensity})"))
        if parsed.certifications:
            active_fields.append(("certifications", f"certification ({'/'.join(parsed.certifications)})"))
        if parsed.watch_with:
            active_fields.append(("watch_with", f"watch with ({parsed.watch_with})"))
        if parsed.avoid_notes:
            active_fields.append(("avoid_notes", f"content exclusions ({', '.join(parsed.avoid_notes)})"))

        suggestions: list[dict[str, Any]] = []
        for field_key, label in active_fields:
            unlocked = sum(
                1
                for rec in self.catalog.values()
                if self._matches_ignoring_set(rec, parsed, {field_key})
            )
            if unlocked > 0:
                suggestions.append(
                    {
                        "relax_filter": label,
                        "matching_titles_unlocked": unlocked,
                    }
                )

        # If relaxing one filter is still 0 (multiple constraints clash), check pair relaxations & solo counts
        if not suggestions and len(active_fields) >= 2:
            from itertools import combinations

            for (f1, l1), (f2, l2) in combinations(active_fields, 2):
                unlocked = sum(
                    1
                    for rec in self.catalog.values()
                    if self._matches_ignoring_set(rec, parsed, {f1, f2})
                )
                if unlocked > 0:
                    suggestions.append(
                        {
                            "relax_filter": f"{l1} + {l2}",
                            "matching_titles_unlocked": unlocked,
                        }
                    )

            if not suggestions:
                for field_key, label in active_fields:
                    solo_count = sum(
                        1
                        for rec in self.catalog.values()
                        if self._matches_only_field(rec, parsed, field_key)
                    )
                    suggestions.append(
                        {
                            "relax_filter": f"keep only {label}",
                            "matching_titles_unlocked": solo_count,
                        }
                    )

        suggestions.sort(key=lambda s: s["matching_titles_unlocked"], reverse=True)
        return suggestions

    @staticmethod
    def _matches_ignoring_set(
        record: dict[str, Any], parsed: ParsedQuery, ignored: set[str]
    ) -> bool:
        """Check whether record matches parsed filters while ignoring multiple fields."""
        temp = ParsedQuery(
            raw_query=parsed.raw_query,
            vibe_query=parsed.vibe_query,
            media_type=None if "media_type" in ignored else parsed.media_type,
            languages=[] if "languages" in ignored else parsed.languages,
            era=None if "era" in ignored else parsed.era,
            min_year=None if "min_year" in ignored else parsed.min_year,
            max_year=None if "max_year" in ignored else parsed.max_year,
            max_runtime_min=None if "max_runtime_min" in ignored else parsed.max_runtime_min,
            min_runtime_min=None if "min_runtime_min" in ignored else parsed.min_runtime_min,
            free_to_watch=None if "free_to_watch" in ignored else parsed.free_to_watch,
            platform_groups=[] if "platform_groups" in ignored else parsed.platform_groups,
            access_types=[]
            if ("access_types" in ignored or "free_to_watch" in ignored)
            else parsed.access_types,
            intensity=None if "intensity" in ignored else parsed.intensity,
            certifications=[] if "certifications" in ignored else parsed.certifications,
            watch_with=None if "watch_with" in ignored else parsed.watch_with,
            avoid_notes=[] if "avoid_notes" in ignored else parsed.avoid_notes,
        )
        return _matches_all_filters(record, temp)

    @staticmethod
    def _matches_only_field(
        record: dict[str, Any], parsed: ParsedQuery, field_key: str
    ) -> bool:
        """Check how many catalog items match a single constraint on its own."""
        all_fields = {
            "media_type",
            "languages",
            "era",
            "min_year",
            "max_year",
            "max_runtime_min",
            "min_runtime_min",
            "free_to_watch",
            "platform_groups",
            "access_types",
            "intensity",
            "certifications",
            "watch_with",
            "avoid_notes",
        }
        ignored = all_fields - {field_key}
        return MovieBuddyRetriever._matches_ignoring_set(record, parsed, ignored)

    def retrieve(self, query: str, top_k: int = 5) -> RetrievalResult:
        """Execute 4-stage deterministic hybrid retrieval over ChromaDB + catalog.json."""
        parsed = parse_query(query)
        cap = max(1, min(top_k, 5))

        anchor_record: dict[str, Any] | None = None
        if parsed.similar_to_title:
            anchor_record = self._resolve_anchor(parsed.similar_to_title)
            if anchor_record is None:
                return RetrievalResult(
                    query=query,
                    parsed=parsed,
                    matched=False,
                    picks=[],
                    total_candidates=0,
                    anchor_title=parsed.similar_to_title,
                    anchor_not_found=True,
                    message=(
                        f"'{parsed.similar_to_title}' is not in the 3,000-title dataset, "
                        "so I cannot look up its exact neighbors. Try describing its mood, "
                        "themes, or language instead."
                    ),
                    relaxation_suggestions=[],
                )

        # Obtain query vector (anchor embedding reused directly from ChromaDB when available)
        if anchor_record is not None:
            got = self.collection.get(
                ids=[anchor_record["title_id"]],
                include=["embeddings"],
            )
            raw_embs = got.get("embeddings")
            if raw_embs is not None and len(raw_embs) > 0:
                emb = raw_embs[0]
                q_vec = emb.tolist() if hasattr(emb, "tolist") else list(emb)
            else:
                q_vec = next(
                    self._get_embedder().embed([anchor_record["search_text"]])
                ).tolist()
        else:
            q_vec = next(self._get_embedder().embed([parsed.vibe_query])).tolist()

        # Pre-compute eligible IDs in catalog.json for exact recall + zero-match check
        eligible_ids = [
            tid
            for tid, rec in self.catalog.items()
            if (anchor_record is None or tid != anchor_record["title_id"])
            and _matches_all_filters(rec, parsed)
        ]

        if not eligible_ids:
            relaxations = self._diagnose_relaxations(parsed)
            active_desc = ", ".join(parsed.active_filter_labels()) or "your constraints"
            if relaxations:
                top_hint = relaxations[0]
                hint_msg = (
                    f"Try relaxing '{top_hint['relax_filter']}', which unlocks "
                    f"{top_hint['matching_titles_unlocked']} matching titles."
                )
            else:
                hint_msg = "Try broadening multiple filters such as language, era, runtime, or platform."
            return RetrievalResult(
                query=query,
                parsed=parsed,
                matched=False,
                picks=[],
                total_candidates=0,
                anchor_title=anchor_record["title"] if anchor_record else None,
                anchor_title_id=anchor_record["title_id"] if anchor_record else None,
                message=f"Nothing in the 3,000-title dataset matched all filters ({active_desc}). {hint_msg}",
                relaxation_suggestions=relaxations,
            )

        # Stage 2: ChromaDB pre-filtered semantic search
        chroma_where = _build_chroma_where(parsed)
        n_fetch = min(200, len(self.catalog))
        res = self.collection.query(
            query_embeddings=[q_vec],
            where=chroma_where,
            n_results=n_fetch,
            include=["distances"],
        )

        sim_by_id: dict[str, float] = {}
        res_ids = (res.get("ids") or [[]])[0]
        res_dists = (res.get("distances") or [[]])[0]
        eligible_set = set(eligible_ids)
        for tid, dist in zip(res_ids, res_dists):
            if tid in eligible_set:
                sim_by_id[tid] = max(0.0, min(1.0, 1.0 - float(dist)))

        # Rare-filter recall fallback: if post-filters pruned all top-200 Chroma hits,
        # score all eligible_ids directly using their stored ChromaDB embeddings.
        if not sim_by_id:
            got_embs = self.collection.get(ids=eligible_ids, include=["embeddings"])
            q_arr = np.asarray(q_vec, dtype=np.float32)
            q_norm = float(np.linalg.norm(q_arr)) or 1.0
            for tid, emb in zip(got_embs["ids"], got_embs["embeddings"]):
                e_arr = np.asarray(emb, dtype=np.float32)
                e_norm = float(np.linalg.norm(e_arr)) or 1.0
                cos_sim = float(np.dot(q_arr, e_arr) / (q_norm * e_norm))
                sim_by_id[tid] = max(0.0, min(1.0, cos_sim))

        scored_picks: list[ScoredPick] = []
        for tid, sim in sim_by_id.items():
            rec = self.catalog[tid]
            comp = _compute_composite_score(sim, rec)
            scored_picks.append(_to_scored_pick(rec, semantic_score=sim, composite_score=comp))

        scored_picks.sort(
            key=lambda p: (p.composite_score, p.semantic_score, p.rating or 0.0),
            reverse=True,
        )

        return RetrievalResult(
            query=query,
            parsed=parsed,
            matched=True,
            picks=scored_picks[:cap],
            total_candidates=len(eligible_ids),
            anchor_title=anchor_record["title"] if anchor_record else None,
            anchor_title_id=anchor_record["title_id"] if anchor_record else None,
            message=f"Found {len(eligible_ids)} matching title(s) in the dataset; returning top {min(cap, len(scored_picks))}.",
        )


def result_to_dict(result: RetrievalResult) -> dict[str, Any]:
    """Serialize RetrievalResult to JSON-friendly dictionary."""
    return asdict(result)
