"""Phase 4 deterministic (no-LLM) retrieval tests."""

from src.ingest import build_index
from src.app.retriever import MovieBuddyRetriever, parse_query


def test_embedding_model_loads_on_first_retrieval_only(monkeypatch) -> None:
    load_calls: list[tuple[str, str]] = []

    class FakeVector:
        def tolist(self) -> list[float]:
            return [0.0] * 384

    class FakeEmbedder:
        def embed(self, texts: list[str]):
            for _ in texts:
                yield FakeVector()

    def fake_load_embedder(model_name, cache_dir):
        load_calls.append((model_name, str(cache_dir)))
        return FakeEmbedder()

    monkeypatch.setattr(build_index, "load_embedder", fake_load_embedder)
    retriever = MovieBuddyRetriever()
    assert load_calls == []

    retriever.retrieve("light comedy movie", top_k=1)
    retriever.retrieve("light comedy movie", top_k=1)
    assert len(load_calls) == 1


def test_parse_query_extracts_facts_free_and_runtime() -> None:
    parsed = parse_query(
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"
    )
    assert parsed.intensity == "Light"
    assert parsed.languages == ["Kannada", "Hindi"]
    assert parsed.max_runtime_min == 119
    assert parsed.free_to_watch is True
    assert "friendship" in parsed.vibe_query.lower()


def test_multi_filter_retrieval_respects_all_constraints() -> None:
    retriever = MovieBuddyRetriever()
    res = retriever.retrieve(
        "Something light about friendship, Kannada or Hindi, under 2 hours, free to watch",
        top_k=5,
    )
    assert 0 <= len(res.picks) <= 5
    if res.matched:
        for pick in res.picks:
            assert pick.intensity == "Light"
            assert pick.language in {"Kannada", "Hindi"}
            assert pick.runtime_min is not None and pick.runtime_min < 120
            assert pick.free_to_watch is True
            assert 0.0 <= pick.semantic_score <= 1.0
            assert 0.0 <= pick.composite_score <= 1.0
    else:
        assert res.relaxation_suggestions


def test_platform_access_pairing_excludes_youtube_rent_on_free_youtube() -> None:
    retriever = MovieBuddyRetriever()
    res = retriever.retrieve("Comedy movie free on YouTube", top_k=5)
    assert res.matched is True
    assert 1 <= len(res.picks) <= 5
    for pick in res.picks:
        assert pick.type == "Movie"
        assert pick.free_to_watch is True
        assert any(
            w["platform_group"] == "YouTube" and w["access_type"] in {"Free", "Free with ads"}
            for w in pick.where_to_watch
        )


def test_safe_family_u_rated_excludes_unknown_cert() -> None:
    retriever = MovieBuddyRetriever()
    res = retriever.retrieve("U-rated family movie to watch with family", top_k=5)
    assert res.matched is True
    assert 1 <= len(res.picks) <= 5
    for pick in res.picks:
        assert pick.certification_in == "U"
        assert pick.certification_in != "Unknown"


def test_more_like_existing_and_duplicate_and_unknown_titles() -> None:
    retriever = MovieBuddyRetriever()

    # Unique title excluded from results
    res_iron = retriever.retrieve("More like Iron Man", top_k=5)
    assert res_iron.matched is True
    assert res_iron.anchor_title == "Iron Man"
    assert len(res_iron.picks) == 5
    assert all(p.title_id != res_iron.anchor_title_id for p in res_iron.picks)

    # Duplicate title name disambiguated deterministically (45 duplicate titles in dataset)
    res_godzilla = retriever.retrieve("More like Godzilla", top_k=5)
    assert res_godzilla.matched is True
    assert res_godzilla.anchor_title == "Godzilla"
    assert len(res_godzilla.picks) == 5

    # Out-of-dataset anchor handled honestly with zero hallucinations
    res_fake = retriever.retrieve("More like Nonexistent Phantom Movie 9999", top_k=5)
    assert res_fake.matched is False
    assert res_fake.anchor_not_found is True
    assert res_fake.picks == []


def test_zero_match_returns_empty_picks_and_relaxation_hints() -> None:
    retriever = MovieBuddyRetriever()

    # Single-filter relaxation case
    res_single = retriever.retrieve(
        "Kannada comedy movie free on Netflix",
        top_k=5,
    )
    assert res_single.matched is False
    assert res_single.picks == []
    assert "nothing" in res_single.message.lower()
    assert len(res_single.relaxation_suggestions) > 0
    assert any(s["matching_titles_unlocked"] > 0 for s in res_single.relaxation_suggestions)

    # Multi-clash impossible filter case
    res_multi = retriever.retrieve(
        "1940s Kannada series under 30 min free on Crunchyroll",
        top_k=5,
    )
    assert res_multi.matched is False
    assert res_multi.picks == []
    assert "nothing" in res_multi.message.lower()
    assert len(res_multi.relaxation_suggestions) > 0
