"""Phase 7: Lightweight FastAPI server connecting ui/index.html to Phases 4-6."""

from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src.app.config import get_settings
from src.app.generator import MovieBuddyGenerator
from src.app.guardrails import check_input, verify_output
from src.app.retriever import MovieBuddyRetriever

_STATE_LOCK = threading.Lock()


class ChatRequest(BaseModel):
    """Incoming stateless chat request from ui/index.html."""

    query: str = Field(..., min_length=0, max_length=500)


def _ensure_services(target_app: FastAPI) -> None:
    """Initialize retriever and generator once in a thread-safe manner."""
    if getattr(target_app.state, "retriever", None) is not None:
        return
    with _STATE_LOCK:
        if getattr(target_app.state, "retriever", None) is not None:
            return
        settings = get_settings()
        target_app.state.settings = settings
        target_app.state.retriever = MovieBuddyRetriever(settings=settings)
        target_app.state.generator = MovieBuddyGenerator(settings=settings)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm up services at server startup."""
    import anyio

    await anyio.to_thread.run_sync(_ensure_services, app)
    yield


app = FastAPI(
    title="Movie Buddy",
    description="Vibe-based movie and series finder for India",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the single-page Stitch UI."""
    settings = getattr(app.state, "settings", None) or get_settings()
    return FileResponse(settings.static_dir / "index.html")


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Render health check endpoint reporting warm index readiness."""
    _ensure_services(app)
    retriever: MovieBuddyRetriever = app.state.retriever
    settings = app.state.settings
    return {
        "status": "ok",
        "catalog_count": len(retriever.catalog),
        "chroma_count": retriever.collection.count(),
        "model_main": settings.groq_model_main,
        "stateless": settings.session_stateless,
    }


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, Any]:
    """Run Phase 6 input guardrail -> Phase 4 retrieval -> Phase 5 Groq -> Phase 6 output guardrail."""
    _ensure_services(app)
    settings = app.state.settings
    retriever: MovieBuddyRetriever = app.state.retriever
    generator: MovieBuddyGenerator = app.state.generator

    # 1. Pre-retrieval input guardrail (Phase 6)
    gate = check_input(request.query)
    if not gate.allowed and gate.refusal_response is not None:
        return {
            "status": gate.refusal_response.status,
            "query": request.query,
            "intro": gate.refusal_response.intro,
            "cards": [],
            "relaxation_advice": gate.refusal_response.relaxation_advice,
            "guardrail_reason": gate.reason,
            "model_used": gate.refusal_response.model_used,
            "latency_ms": 0.0,
        }

    # 2. Deterministic hybrid retrieval (Phase 4)
    retrieval = retriever.retrieve(request.query, top_k=settings.top_k_results)

    # 3. Grounded Groq generation (Phase 5)
    generation = generator.generate(retrieval)

    # 4. Post-LLM output guardrail (Phase 6)
    verified = verify_output(generation, retrieval, retriever.catalog)

    return {
        "status": verified.status,
        "query": request.query,
        "intro": verified.intro,
        "cards": [asdict(card) for card in verified.cards],
        "relaxation_advice": verified.relaxation_advice,
        "guardrail_reason": None,
        "model_used": verified.model_used,
        "latency_ms": verified.latency_ms,
    }


if __name__ == "__main__":
    cfg = get_settings()
    port = int(os.getenv("PORT", str(cfg.app_port)))
    uvicorn.run("src.app.main:app", host=cfg.app_host, port=port, reload=False)
