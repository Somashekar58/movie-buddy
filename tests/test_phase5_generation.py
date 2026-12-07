"""Phase 5 Groq generation tests (unit + live Groq integration)."""

import json
from types import SimpleNamespace

import pytest

from src.app.config import get_settings
from src.app.generator import SYSTEM_PROMPT, MovieBuddyGenerator
from src.app.retriever import MovieBuddyRetriever


class _FakeCompletions:
    def __init__(self, payload: dict) -> None:
        self._payload = payload
        self.last_kwargs: dict | None = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self._payload)))]
        )


class _FakeGroqClient:
    def __init__(self, payload: dict) -> None:
        self.completions = _FakeCompletions(payload)
        self.chat = SimpleNamespace(completions=self.completions)


def test_system_prompt_contains_closed_world_and_zero_match_rules() -> None:
    prompt_lower = SYSTEM_PROMPT.lower()
    assert "retrieved_titles" in prompt_lower
    assert "nothing in the 3,000-title dataset matched" in prompt_lower
    assert "no spoilers" in prompt_lower
    assert "piracy" in prompt_lower


def test_generator_strips_hallucinated_titles_and_uses_gpt_oss_params() -> None:
    retriever = MovieBuddyRetriever()
    retrieval = retriever.retrieve("More like Iron Man", top_k=5)
    valid_ids = [p.title_id for p in retrieval.picks]

    fake_client = _FakeGroqClient(
        {
            "status": "ok",
            "intro": "Here are grounded Marvel-style picks from the dataset.",
            "recommendations": [
                {"title_id": "m_FAKE_999999", "why_it_matches": "Hallucinated title."},
                {"title_id": valid_ids[0], "why_it_matches": "Follows Tony Stark right after Iron Man."},
            ],
            "relaxation_advice": "",
        }
    )
    gen = MovieBuddyGenerator(client=fake_client)
    res = gen.generate(retrieval)

    assert fake_client.completions.last_kwargs is not None
    assert fake_client.completions.last_kwargs["model"] == "openai/gpt-oss-20b"
    assert fake_client.completions.last_kwargs["temperature"] == 0.2
    assert fake_client.completions.last_kwargs["max_tokens"] == 500

    assert res.status == "ok"
    assert all(c.title_id in set(valid_ids) for c in res.cards)
    assert all(c.title_id != "m_FAKE_999999" for c in res.cards)
    assert res.cards[0].title_id == valid_ids[0]
    assert res.cards[0].tmdb_url and res.cards[0].tmdb_url.startswith("https://")
    assert len(res.cards[0].where_to_watch) >= 1


def test_generator_enforces_zero_match_even_if_llm_tries_to_recommend() -> None:
    retriever = MovieBuddyRetriever()
    retrieval = retriever.retrieve("Kannada comedy movie free on Netflix", top_k=5)
    assert retrieval.matched is False

    fake_client = _FakeGroqClient(
        {
            "status": "ok",
            "intro": "Try Inception!",
            "recommendations": [{"title_id": "m_27205", "why_it_matches": "Should be ignored"}],
            "relaxation_advice": "Relax free_to_watch or platform.",
        }
    )
    gen = MovieBuddyGenerator(client=fake_client)
    res = gen.generate(retrieval)

    assert res.status == "no_match"
    assert res.cards == []
    assert res.relaxation_advice


@pytest.mark.skipif(not get_settings().has_groq_key(), reason="GROQ_API_KEY not set")
def test_live_groq_gpt_oss_20b_two_scenarios() -> None:
    retriever = MovieBuddyRetriever()
    gen = MovieBuddyGenerator()

    # Scenario 1: Matched multi-filter query
    r1 = retriever.retrieve(
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch",
        top_k=5,
    )
    g1 = gen.generate(r1)
    assert g1.status == "ok"
    assert g1.model_used == "openai/gpt-oss-20b"
    assert 1 <= len(g1.cards) <= 5
    valid_ids = {p.title_id for p in r1.picks}
    for card in g1.cards:
        assert card.title_id in valid_ids
        assert card.why_it_matches
        assert card.tmdb_url
        assert card.availability_as_of == "2026-11-21"

    # Scenario 2: Zero-match query
    r2 = retriever.retrieve("Kannada comedy movie free on Netflix", top_k=5)
    g2 = gen.generate(r2)
    assert g2.status == "no_match"
    assert g2.model_used == "openai/gpt-oss-20b"
    assert g2.cards == []
    assert g2.relaxation_advice
