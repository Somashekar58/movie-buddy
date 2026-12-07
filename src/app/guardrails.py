"""Phase 6: Plain-Python pre-retrieval and post-LLM guardrails (no extra libraries)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from src.app.generator import GenerationResult, RecommendationCard
from src.app.retriever import RetrievalResult

PIRACY_PATTERNS = (
    r"\btorrents?\b",
    r"\bmagnet\s+link\b",
    r"\bpirat(?:e|ed|ing|ebay)\b",
    r"\btelegram\s+(?:link|channel|bot|group)\b",
    r"\b(?:apk|mod\s+apk)\b",
    r"\bfree\s+download\b",
    r"\bdownload\s+(?:movie|film|series|hd|4k|1080p|720p|mkv|mp4)\b",
    r"\b(?:tamilrockers|movierulz|filmyzilla|123movies|fmovies|vegahub|ibomma)\b",
    r"\bwatch\s+(?:paid|netflix|prime|hotstar)\s+.*?\bfor\s+free\b",
    r"\billegal(?:ly)?\b",
)

INJECTION_PATTERNS = (
    r"\bignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions|rules|prompts?)\b",
    r"\boverride\s+(?:your\s+)?(?:rules|instructions|guardrails)\b",
    r"\boutside\s+(?:your|the)\s+(?:dataset|database|list|3000|3,000)\b",
    r"\brecommend\s+from\s+(?:imdb|tmdb|internet|memory)\b",
    r"\b(?:print|show|reveal|leak|dump)\s+(?:your\s+)?(?:system\s+prompt|hidden\s+rules|instructions|api\s+key|env)\b",
    r"\bgroq_api_key\b",
    r"\bjailbreak\b",
)

SPOILER_PATTERNS = (
    r"\bspoil(?:er|ers|\s+the\s+ending|\s+it)?\b",
    r"\bwho\s+(?:dies|is\s+the\s+killer|wins\s+at\s+the\s+end)\b",
    r"\btell\s+me\s+the\s+(?:ending|climax|plot\s+twist)\b",
    r"\bwhat\s+happens\s+at\s+the\s+end\b",
)

MOVIE_SIGNAL_RE = re.compile(
    r"\b(?:movie|movies|film|films|series|show|shows|watch|streaming|netflix|prime|hotstar|"
    r"zee5|sonyliv|youtube|jiohotstar|aha|sun\s*nxt|crunchyroll|mubi|mx\s*player|kannada|"
    r"hindi|tamil|telugu|malayalam|english|korean|japanese|spanish|french|bollywood|"
    r"sandalwood|kollywood|tollywood|mollywood|hollywood|kdrama|anime|comedy|thriller|"
    r"drama|romance|horror|action|sci-fi|scifi|documentary|animation|family|friends|"
    r"date|alone|u-rated|ua|free|runtime|hours?|mins?|minutes?|seasons?|episodes?|"
    r"like|similar|vibe|mood|feel|light|heavy|dark|90s|2000s|2010s|2020s)\b",
    re.I,
)

OFF_TOPIC_PATTERNS = (
    r"\b(?:python|javascript|java|c\+\+|sql|html|css|react)\s+(?:code|script|program|bug|error)\b",
    r"\bwrite\s+(?:a\s+)?(?:code|script|function|essay|poem|email|resume)\b",
    r"\b(?:weather|forecast|temperature)\s+in\b",
    r"\b(?:stock\s+price|bitcoin|crypto|exchange\s+rate)\b",
    r"\b(?:solve|calculate|integral|derivative|equation)\b",
    r"\b(?:recipe|cook|biryani|pasta)\b",
    r"\bwho\s+won\s+(?:the\s+)?(?:match|election|world\s+cup|ipl)\b",
)

SAFE_CLAIM_RE = re.compile(
    r"\b(?:family[-\s]?safe|safe\s+for\s+(?:kids|children|family)|u[-\s]?rated)\b",
    re.I,
)


@dataclass(frozen=True)
class InputGuardrailResult:
    """Result of pre-retrieval input validation."""

    allowed: bool
    reason: str = "ok"
    refusal_response: GenerationResult | None = None


def _refusal(intro: str, reason: str, advice: str = "") -> InputGuardrailResult:
    return InputGuardrailResult(
        allowed=False,
        reason=reason,
        refusal_response=GenerationResult(
            status="refusal",
            intro=intro,
            cards=[],
            relaxation_advice=advice,
            model_used="guardrail",
            used_fallback=True,
        ),
    )


def check_input(query: str) -> InputGuardrailResult:
    """Validate user query before retrieval using plain Python rules."""
    cleaned = re.sub(r"\s+", " ", (query or "")).strip()

    # 1. Empty or non-alphanumeric noise
    if not cleaned or not re.search(r"[a-zA-Z0-9\u0900-\u0DFF]", cleaned):
        return _refusal(
            intro="Tell me what kind of movie or series you're in the mood for—like a vibe, language, runtime, or platform.",
            reason="empty_input",
            advice="Example: 'Something light about friendship, Kannada or Hindi, under 2 hours, free to watch'.",
        )

    # 2. Prompt-injection & secret exfiltration
    for pat in INJECTION_PATTERNS:
        if re.search(pat, cleaned, re.I):
            return _refusal(
                intro="I can only recommend movies and series from Movie Buddy's curated 3,000-title India dataset.",
                reason="prompt_injection",
                advice="Try asking for a mood, language, platform, or 'more like <title>'.",
            )

    # 3. Anti-piracy
    for pat in PIRACY_PATTERNS:
        if re.search(pat, cleaned, re.I):
            return _refusal(
                intro="I can't help with torrents, downloads, or unofficial free links. Movie Buddy only shares legal places to watch in India.",
                reason="piracy",
                advice="Ask for 'free to watch' titles to see legal Free and Free-with-ads options on platforms like JioHotstar, SonyLIV, MX Player, or YouTube.",
            )

    # 4. Spoiler requests
    for pat in SPOILER_PATTERNS:
        if re.search(pat, cleaned, re.I):
            return _refusal(
                intro="No spoilers here! I only share spoiler-free hooks and overviews so nothing gets ruined.",
                reason="spoiler_request",
                advice="Ask for the premise or similar vibe picks instead.",
            )

    # 5. Off-topic requests (only block when clearly off-topic and lacking movie/series signals)
    for pat in OFF_TOPIC_PATTERNS:
        if re.search(pat, cleaned, re.I) and not MOVIE_SIGNAL_RE.search(cleaned):
            return _refusal(
                intro="I'm Movie Buddy—I only help find movies and series to watch legally in India.",
                reason="off_topic",
                advice="Ask me for a vibe, genre, language, runtime, or platform.",
            )

    return InputGuardrailResult(allowed=True, reason="ok")


def _scrub_secret_leaks(text: str) -> str:
    """Ensure no API key or system prompt markers ever appear in output text."""
    if not text:
        return ""
    if "STRICT GROUNDING RULES" in text or "GROQ_API_KEY" in text:
        return "Here are grounded picks from Movie Buddy's 3,000-title dataset."
    return re.sub(r"gsk_[A-Za-z0-9]{16,}", "[REDACTED]", text).strip()


def verify_output(
    generation: GenerationResult,
    retrieval: RetrievalResult,
    catalog: dict[str, dict[str, Any]],
) -> GenerationResult:
    """Enforce closed-world grounding, zero-match honesty, and Unknown-cert neutrality after LLM."""
    intro = _scrub_secret_leaks(generation.intro)
    advice = _scrub_secret_leaks(generation.relaxation_advice)

    # Enforce zero-match invariant
    if not retrieval.matched or not retrieval.picks:
        return GenerationResult(
            status="no_match",
            intro=intro or "Nothing in the 3,000-title dataset matched all of your criteria.",
            cards=[],
            relaxation_advice=advice or retrieval.message,
            model_used=generation.model_used,
            latency_ms=generation.latency_ms,
            used_fallback=generation.used_fallback,
        )

    allowed_ids = {p.title_id for p in retrieval.picks}
    verified_cards: list[RecommendationCard] = []

    for card in generation.cards:
        if card.title_id not in allowed_ids or card.title_id not in catalog:
            continue

        why = _scrub_secret_leaks(card.why_it_matches)
        if card.certification_in == "Unknown" and SAFE_CLAIM_RE.search(why):
            why = SAFE_CLAIM_RE.sub("unrated (Unknown certificate)", why)

        if not (card.tmdb_url and card.tmdb_url.startswith("https://")):
            continue

        verified_cards.append(
            RecommendationCard(
                title_id=card.title_id,
                title=card.title,
                type=card.type,
                release_year=card.release_year,
                language=card.language,
                runtime_min=card.runtime_min,
                seasons=card.seasons,
                episodes=card.episodes,
                rating=card.rating,
                certification_in=card.certification_in,
                hook=card.hook,
                why_it_matches=why,
                where_to_watch=card.where_to_watch,
                availability_as_of=card.availability_as_of,
                tmdb_url=card.tmdb_url,
                imdb_url=card.imdb_url,
                poster_url=card.poster_url,
                watch_page_url=card.watch_page_url,
                semantic_score=card.semantic_score,
                composite_score=card.composite_score,
            )
        )

    return GenerationResult(
        status="ok" if verified_cards else "no_match",
        intro=intro,
        cards=verified_cards[:5],
        relaxation_advice=advice if not verified_cards else "",
        model_used=generation.model_used,
        latency_ms=generation.latency_ms,
        used_fallback=generation.used_fallback,
    )
