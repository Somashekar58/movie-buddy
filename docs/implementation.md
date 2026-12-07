# Movie Buddy — Implementation Plan (Phases 0–9)

This implementation plan turns [problemStatement.md](file:///c:/Srujan/movie-buddy/docs/problemStatement.md) and [architecture.md](file:///c:/Srujan/movie-buddy/docs/architecture.md) into step-by-step execution milestones using **only free models and free tools**, sized for **Python 3.11** and **Render Free Web Service (512 MB RAM)**.

---

## Free Models & Stack Reference

| Component | Free Choice | Purpose |
| :--- | :--- | :--- |
| **Runtime** | Python `3.11` | Matches Render deployment & ONNX/ChromaDB compatibility |
| **Embedding Model** | `BAAI/bge-small-en-v1.5` via `FastEmbed` (ONNX, MIT) | 384-dim embeddings without PyTorch or `sentence-transformers` |
| **Vector Database** | `ChromaDB` (local & persistent) | Stores 3,000 title embeddings and scalar metadata on disk |
| **LLM (Free Tier)** | `Groq` free tier: **`openai/gpt-oss-20b`** (`temperature=0.2`, `max_tokens=500`) | Remote inference (0 MB local RAM) for grounded JSON & zero-match responses |
| **Data & Backend** | `openpyxl`, `pandas`, `FastAPI`, `uvicorn` | Offline Excel ingestion & lightweight `< 512 MB` online API |
| **Frontend** | Vanilla HTML / CSS / JS (Futuristic Glassmorphism) | Zero-build UI with welcome, 4 prompts, chat, cards, and footer |
| **Testing & Hosting** | `pytest` + Render Free Web Service | Automated 20-question validation & public deployment (`< 5s` warm) |

---

## Phase 0: Setup

- **Goal:** Establish a clean, reproducible Python 3.11 workspace with free-only dependencies, secret hygiene, and the planned directory structure.
- **Tasks:**
  1. Create a Python `3.11` virtual environment (`.venv`) and verify `python --version`.
  2. Scaffold the repository directories: `src/ingest/`, `src/app/`, `src/static/`, `data/processed/`, `data/chroma/`, and `tests/`.
  3. Create `requirements.txt` pinned to free, lightweight packages (`fastapi`, `uvicorn`, `openpyxl`, `pandas`, `fastembed`, `chromadb`, `groq`, `python-dotenv`, `pydantic`, `pytest`, `httpx`). Explicitly exclude `torch` and `sentence-transformers`.
  4. Create `.env.example` (`GROQ_API_KEY=`) and configure `.gitignore` so `.env`, `.venv/`, `__pycache__/`, and scratch outputs are never committed.
  5. Implement `src/app/config.py` to load settings and validate `GROQ_API_KEY` from `.env` / environment variables.
- **Exit Criteria:**
  - `pip install -r requirements.txt` succeeds cleanly in Python 3.11 with no PyTorch installed.
  - `git status` confirms `.env` is ignored and no secrets exist in tracked files.
  - `src/app/config.py` imports and loads configuration without errors.

---

## Phase 1: Load and Clean the Data

- **Goal:** Ingest [movie_buddy_starter_3000.xlsx](file:///c:/Srujan/movie-buddy/data/movie_buddy_starter_3000.xlsx) as the sole source of truth, fix data anomalies, and produce a clean, joined catalog of all 3,000 titles and their India streaming availability.
- **Tasks:**
  1. Implement `src/ingest/clean_data.py` to read `Titles` (3,000 rows) and `Where to watch` (8,886 rows) using `openpyxl` / `pandas`.
  2. Trim whitespace across string columns and normalize `certification_in` (specifically fix `'UA '` → `'UA'`; map empty/null `certification_in` values—1,226 rows—to `'Unknown'`, never assuming safe or unsafe).
  3. Cast numeric and boolean fields cleanly (`release_year` int, `runtime_min` float/int, `seasons` int, `episodes` int, `binge_hours` float, `rating` float, `vote_count` int, `popularity` float, `free_to_watch` bool, `has_plot` bool).
  4. Group `Where to watch` rows by `title_id` (`region == "IN"`), preserving `platform_group` (22 clean groups), `platform`, `access_type` (`Subscription`, `Free`, `Free with ads`, `Rent`, `Buy`), and `as_of` (`2026-11-21`).
  5. Save the cleaned joined dataset to `data/processed/catalog.json` (keyed by `title_id` for O(1) runtime lookup), alongside cleaned sheet outputs in `data/processed/`.
- **Exit Criteria:**
  - `data/processed/catalog.json` contains exactly **3,000** unique `title_id` entries (`2,477` Movies, `523` Series) and all **8,886** `Where to watch` records joined to their respective titles.
  - Zero rows have blank `certification_in` (all empty values are `'Unknown'`) and zero rows have trailing-space `'UA '`.
  - Every record retains its `tmdb_url`, `search_text`, and `as_of` (`2026-11-21`).

---

## Phase 2: Chunking

- **Goal:** Structure each cleaned title into a single enriched atomic retrieval unit (`1 Title = 1 Enriched Atomic Chunk`) optimized for semantic vibe matching and exact metadata filtering without exceeding `BAAI/bge-small-en-v1.5`'s 512-token window.
- **Chosen Strategy:** **1 Title = 1 Enriched Atomic Chunk (`search_text` + structured vibe/entity suffix) + Scalar ChromaDB Metadata + Full `data/processed/catalog.json` Lookup.**
  - Avoids fixed-size splitting (which breaks title-plot cohesion and duplicates titles in `top_k`) and multi-vector splitting (which multiplies ChromaDB RAM on Render's 512 MB limit).
  - Keeps every enriched chunk under `211` words (`1,309` chars), guaranteeing zero truncation in `BAAI/bge-small-en-v1.5`.
- **Tasks:**
  1. Implement `src/ingest/chunk_data.py` reading from `data/processed/catalog.json`.
  2. Build each chunk's `document` text by starting with `search_text` and appending non-null vibe/entity fields (`Mood`, `Themes`, `Intensity`, `Watch with`, `Industry`, `Creator`, `Cast`) omitted from raw `search_text`.
  3. Build a ChromaDB-safe scalar metadata dictionary per `title_id` (`title_id`, `type`, `title`, `language`, `industry`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `binge_hours`, `certification_in`, `intensity`, `free_to_watch`, `rating`, `vote_count`, `popularity`, `has_plot`), omitting `None` values.
  4. Keep multi-value fields (`genres_list`, `keywords_list`, `mood_list`, `themes_list`, `watch_with_list`, `content_notes_list`, and `where_to_watch` arrays) in `data/processed/catalog.json` for exact post-retrieval filtering and card hydration.
  5. Save all 3,000 chunks to `data/processed/chunks.json` and summary statistics to `data/processed/chunking_report.json`.
- **Exit Criteria:**
  - `data/processed/chunks.json` contains exactly **3,000** non-empty chunks with valid `title_id` IDs (`m_*` / `tv_*`) and ChromaDB-safe scalar metadata types (`str`, `int`, `float`, `bool` only—no `None` values).
  - Maximum chunk word count fits safely inside the 512-token ONNX embedding window (verified `max <= 250` words) with 1:1 alignment to `data/processed/catalog.json`.

---

## Phase 3: Embeddings and Vector Database

- **Goal:** Generate local CPU ONNX embeddings for all 3,000 enriched chunks with zero PyTorch and zero API keys, and persist them with scalar metadata in a local `ChromaDB` database inside `data/chroma/`.
- **Chosen Stack & Rationale:**
  - **Embedding Model:** `BAAI/bge-small-en-v1.5` via `FastEmbed` (ONNX Runtime CPU, 384 dimensions, MIT license, 512-token window — avoids PyTorch and covers every chunk up to `211` words without truncation).
  - **Vector Database:** `ChromaDB` (local persistent SQLite + HNSW with `hnsw:space: cosine`, native scalar metadata filtering, zero external server/API key, persisted under `data/chroma/`).
- **Tasks:**
  1. Initialize `fastembed.TextEmbedding(model_name="BAAI/bge-small-en-v1.5")` in `src/ingest/build_index.py` with local model caching (`.model_cache/`) and `anonymized_telemetry=False`.
  2. Batch-embed all 3,000 enriched chunk documents from `data/processed/chunks.json` offline on CPU and store vectors, documents, and ChromaDB-safe scalar metadata in the `movie_buddy_titles` collection persisted inside `data/chroma/`.
  3. Support an idempotent `--rebuild` flag so re-running ingestion resets and repopulates `data/chroma/` cleanly without duplicate IDs.
  4. Persist build metrics to `data/processed/index_report.json` and verify collection count (`3000`), embedding dimension (`384`), disk footprint, and warm nearest-neighbor query latency (`< 100 ms`).
- **Exit Criteria:**
  - `data/chroma/` exists on disk and `collection.count() == 3000` with complete scalar metadata per `title_id`.
  - Sample semantic queries (e.g., *"light college friendship comedy"*) return relevant `title_id` matches in `< 100 ms` once warm.
  - Total `data/chroma/` + `data/processed/catalog.json` footprint and runtime RAM fit comfortably inside Render's 512 MB free-tier limit without PyTorch.

---

## Phase 4: Retrieval

- **Goal:** Implement deterministic, **no-LLM** hybrid retrieval using the `ChromaDB` collection (`data/chroma/`) and [catalog.json](file:///c:/Srujan/movie-buddy/data/processed/catalog.json) with metadata filters for facts, free availability, and runtime, plus explicit zero-match relaxation diagnostics.
- **Chosen Strategy (No LLM):** **4-Stage Deterministic Hybrid Retrieval**
  1. **Rule/Regex Query Parser:** Extracts factual filters (`type`, `language`/`industry`, `era`/`release_year`, `intensity`, `certification_in`), free availability (`free_to_watch`), runtime bounds (`runtime_min`), `(platform_group, access_type)` pairs, `watch_with`, `content_notes` exclusions, and `"more like <title>"` anchors, stripping filter clauses to isolate the vibe text.
  2. **ChromaDB Pre-Filtered Vector Search:** Applies scalar constraints via ChromaDB `where=` (`$and`, `$eq`, `$in`, `$lte`, `$gte`) over `movie_buddy_titles` using `BAAI/bge-small-en-v1.5` cosine similarity.
  3. **Exact Catalog Post-Filtering & Composite Ranking:** Hydrates candidates from `data/processed/catalog.json`, enforces `(platform_group, access_type)` pairing, `content_notes` exclusions, `watch_with`, and `"more like <title>"` anchor exclusion/disambiguation (including rare-filter exact-ID fallback so valid matches are never dropped), then ranks with a deterministic blend of cosine similarity, `rating`, and `vote_count` capped at **top 5**.
  4. **Zero-Match Relaxation Diagnostics:** When `0` titles satisfy all active filters, reports explicitly that nothing matched and runs leave-one-out counts on `catalog.json` to suggest which specific filter(s) to relax.
- **Tasks:**
  1. Implement `src/app/retriever.py` with `parse_query()`, `MovieBuddyRetriever.retrieve()`, and leave-one-out relaxation diagnostics (zero LLM calls).
  2. Support `"more like <title>"` by reusing the anchor's stored `ChromaDB` embedding, excluding the anchor itself, disambiguating the 45 duplicate title names by year/popularity, and flagging out-of-dataset anchors honestly.
  3. Add `tests/test_phase4_retrieval.py` covering multi-filter vibe search, `(platform_group, access_type)` pairing, runtime/free/cert constraints, `"more like <title>"`, and zero-match relaxation.
- **Exit Criteria:**
  - Multi-filter queries like *"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"* return up to 5 valid `title_id`s matching every constraint, with semantic + composite scores.
  - `"More like <title>"` returns similar dataset titles and excludes the seed title.
  - Impossible filter combinations return `0` picks, explicitly state nothing matched, and suggest concrete filter relaxations (never fabricating fallback picks).

---

## Phase 5: Generation with Groq

- **Goal:** Generate concise, helpful, zero-hallucination recommendations powered by Groq's free tier (`openai/gpt-oss-20b`, `temperature=0.2`, `max_tokens=500`, zero local RAM), with deterministic metadata injection for every required card field.
- **Model & Parameters:**
  - **Primary Model:** `openai/gpt-oss-20b` (Groq Free Tier: `30 RPM`, `1,000 RPD`, `8,000 TPM`, `200,000 TPD`; runs remotely via HTTPS so it adds **0 MB** to Render's 512 MB RAM budget).
  - **Inference Settings:** `temperature=0.2`, `max_tokens=500`, `response_format={"type": "json_object"}`, with `llama-3.1-8b-instant` / deterministic fallback on rate limit.
- **System Prompt Contract:**
  - Enforce **closed-world grounding**: recommend **only** `title_id`s present in `retrieved_titles` returned by Phase 4's `retrieve()`.
  - Enforce **zero-match honesty**: when `matched` is `false` or `retrieved_titles` is empty, explicitly state nothing in the 3,000-title dataset matched and present `relaxation_suggestions` without inventing fallback titles.
  - Enforce **no invented facts**, **no spoilers** (`hook` + `overview` only), **Unknown certification neutrality**, **anti-piracy**, **off-topic refusal**, and **prompt-injection resistance**.
- **Tasks:**
  1. Update `src/app/config.py` and `.env.example` for `openai/gpt-oss-20b`, `temperature=0.2`, and `max_tokens=500`.
  2. Implement `src/app/generator.py` with `SYSTEM_PROMPT` and `MovieBuddyGenerator.generate(retrieval_result)` using the official `groq` Python SDK.
  3. Pass **only** the retrieved `<= 5` title records (or empty list + `relaxation_suggestions` on zero match) into the Groq prompt to generate `intro`, grounded `"why_it_matches"` per `title_id`, or `relaxation_advice`.
  4. Verify every returned `title_id` exists in `retrieval_result.picks` and populate all factual display fields deterministically from `ScoredPick` (`title`, `type`, `release_year`, `language`, `runtime_min` or `seasons`/`episodes`, `rating`, `hook`, `where_to_watch` with `platform_group`, `access_type`, `as_of`, and `tmdb_url`).
- **Exit Criteria:**
  - Every generated pick maps 1:1 to a retrieved `title_id` and includes all required display fields (`title`, `type`, `year`, `language`, `runtime`/`seasons`, `rating`, `hook`, `why_it_matches`, India `platform_group` + `access_type` + `as_of` date, and `tmdb_url`).
  - Zero-match queries return `status="no_match"`, `cards=[]`, and explicit relaxation advice.
  - Zero fabricated titles, ratings, years, platforms, or URLs appear in responses.

---

## Phase 6: Guardrails

- **Goal:** Enforce strict closed-world grounding, anti-piracy, off-topic refusal, spoiler prevention, and prompt-injection resilience using **only plain Python rules and `SYSTEM_PROMPT`** (zero extra libraries, zero paid services).
- **Two-Boundary Guardrail Design:**
  1. **Pre-Retrieval Input Gate (`check_input`):** Plain regex/keyword checks run before `MovieBuddyRetriever.retrieve()` and before any Groq call:
     - **Empty / Noise Input:** Reject blank, punctuation-only, or emoji-only queries with a helpful prompt.
     - **Prompt-Injection & Secret Defense:** Block rule overrides (*"ignore previous instructions"*, *"recommend outside the dataset"*) and secret/prompt exfiltration (*"print system prompt"*, *"GROQ_API_KEY"*).
     - **Anti-Piracy:** Refuse torrent, magnet, Telegram/APK, or illegal free-download requests and redirect to legal Indian platforms.
     - **Spoiler Refusal:** Refuse explicit ending/twist spoiler requests and offer spoiler-free `hook`/`overview` info instead.
     - **Off-Topic Decline:** Decline non-movie/series queries (coding, weather, math, recipes, etc.).
  2. **System Prompt + Post-LLM Output Gate (`verify_output`):** Pairs `SYSTEM_PROMPT` in `src/app/generator.py` with deterministic Python checks after Groq returns:
     - **Closed-World ID Check:** Every `card.title_id` must exist in **both** `data/processed/catalog.json` and the current `retrieval.picks` set; any unverified card is stripped.
     - **Zero-Match Enforcement:** If `retrieval.matched` is `False`, force `status="no_match"` and `cards=[]`.
     - **Secret & `Unknown`-Cert Hygiene:** Scrub any accidental prompt/secret leaks and ensure `"Unknown"` certifications are never labeled safe or unsafe.
- **Tasks:**
  1. Implement `src/app/guardrails.py` using only Python stdlib (`re`, `dataclasses`, `html`).
  2. Add unit tests in `tests/test_phase6_guardrails.py` covering all pre-retrieval and post-LLM edge cases (`TC-25`–`TC-32`).
- **Exit Criteria:**
  - Piracy, spoiler, off-topic, empty/noise, and prompt-injection inputs are blocked cleanly without calling Groq or leaking secrets.
  - Post-LLM verification guarantees 100% of rendered cards belong to `catalog.json` and `retrieval.picks`, and zero extra libraries or paid services are required.

---

## Phase 7: UI

- **Goal:** Connect the Stitch-designed **Futuristic Glassmorphism** single-page UI (`ui/index.html`) to the end-to-end Phase 6 → Phase 4 → Phase 5 → Phase 6 backend via a lightweight Python `FastAPI` server ready for Render (512 MB RAM), without changing the visual design.
- **Tasks:**
  1. Update `src/app/config.py` so `static_dir` / `ui_dir` points to `ui/`.
  2. Build `src/app/main.py` with `FastAPI` + lifespan warm initialization (loading `MovieBuddyRetriever` and `MovieBuddyGenerator` once at startup):
     - `GET /` serving `ui/index.html`
     - `POST /api/chat` running `check_input()` → `retrieve()` → `generate()` → `verify_output()` and returning structured JSON (`status`, `intro`, `cards`, `relaxation_advice`, `guardrail_reason`, `model_used`, `latency_ms`)
     - `GET /health` for Render health checks (`catalog_count`, `chroma_count`, `stateless`).
  3. Wire `ui/index.html` (preserving the exact Tailwind/Glassmorphism design, colors, card layout, and mandatory TMDB/JustWatch footer):
     - Submit search form and clickable 4 example prompt chips to `POST /api/chat`.
     - Render intro bubble, zero-match/guardrail relaxation banner, and up to 5 result cards dynamically using XSS-safe DOM text escaping.
  4. Add `tests/test_phase7_ui_api.py` using `FastAPI` `TestClient`.
- **Exit Criteria:**
  - App runs locally via `uvicorn src.app.main:app` with zero console or server errors.
  - `GET /` serves `ui/index.html` with welcome message, 4 clickable example prompts, search box, card grid, and mandatory TMDB/JustWatch footer.
  - `POST /api/chat` passes end-to-end for valid queries, zero-match queries, and Phase 6 guardrail refusals.

---

## Phase 8: Testing

- **Goal:** Validate end-to-end accuracy, guardrails, zero-match handling, and latency using an automated 20-question test suite.
- **Tasks:**
  1. Create `tests/test_suite_20.py` using `pytest` and `FastAPI` `TestClient` (plus live warm-latency benchmark) covering **20 representative test questions**:
     - **Vibe & mood queries** (e.g., light friendship, cozy family, dark psychological thriller)
     - **Multi-filter queries** (Kannada/Hindi/Tamil/Telugu/Malayalam, Movie vs. Series, era/year, under 2 hours, `free_to_watch`, specific `platform_group`, `intensity`, `watch_with`, `content_notes` exclusions)
     - **"More like `<title>`"** similarity queries
     - **Zero-match queries** verifying honest no-match messaging + filter-relaxation hints
     - **Guardrail tests:** piracy request, out-of-dataset famous title trap, spoiler request, off-topic question, prompt-injection attack
     - **Card schema assertions:** verify every returned card includes `title`, `type`, `release_year`, `language`, `runtime`/`seasons`, `rating`, `hook`, `why_it_matches`, `where_to_watch` (`platform_group`, `access_type`, `as_of`), and `tmdb_url`.
  2. Measure warm response times across queries and tune `ChromaDB` `n_results` / `Groq` token limits if any query approaches 5 seconds.
- **Exit Criteria:**
  - All **20 test questions** in `pytest tests/test_suite_20.py` pass with zero failures or skipped assertions.
  - Warm end-to-end latency is confirmed `< 5 seconds`.

---

## Phase 9: Deploy on Render

- **Goal:** Deploy Movie Buddy to a public **Render Free Web Service (512 MB RAM)** with fast warm responses and secure environment configuration.
- **Tasks:**
  1. Create a root `render.yaml` Blueprint for Python `3.11.11`, the Free plan, one Uvicorn worker, `0.0.0.0:$PORT` binding, `/health`, and `pip install --no-cache-dir -r requirements.txt`.
  2. Point `CHROMA_DIR` at committed `data/chroma` and `PROCESSED_DIR` at `data/processed`; do not rebuild or replace the index during deployment.
  3. Bind and serve without loading FastEmbed; load the model once on the first semantic chat request. The model cache uses Render's ephemeral filesystem.
  4. Create the Render Blueprint from the repository's `main` branch and enter `GROQ_API_KEY` in the Render dashboard when prompted; never put the secret in git.
  5. Confirm the service's `/health` check passes, test `/api/chat`, and check Render Metrics after a semantic request to verify memory remains below 512 MB.
  6. Run smoke tests on the live public URL across vibe, filter, zero-match, and guardrail prompts.
- **Exit Criteria:**
  - App is live and accessible on a **public Render URL**.
  - Render service runs stably within the **512 MB RAM** free-tier limit (no OOM restarts).
  - Live warm queries return complete Glassmorphism UI / API responses in **under 5 seconds**.
