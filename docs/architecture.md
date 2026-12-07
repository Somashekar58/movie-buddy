# Movie Buddy — System Architecture

This document translates [problemStatement.md](file:///c:/Srujan/movie-buddy/docs/problemStatement.md) into a concrete **two-stage architecture** built exclusively with **free tools** and sized for **Render Free Web Service (512 MB RAM)** with **< 5 second** warm response times.

The system is intentionally split into:
1. **Offline Ingestion (Build / Prep Time):** Reads [movie_buddy_starter_3000.xlsx](file:///c:/Srujan/movie-buddy/data/movie_buddy_starter_3000.xlsx), cleans and joins all 3,000 titles with India streaming availability, embeds `search_text` using ONNX `FastEmbed`, and persists a local `ChromaDB` vector store plus a clean catalog lookup artifact.
2. **Online Retrieval & Generation (Request Time):** Runs a lightweight `FastAPI` service with input/output guardrails, structured filter extraction, hybrid vector + metadata retrieval, `Groq` free-tier grounded generation, and a Futuristic Glassmorphism web UI.

---

## 1. High-Level System Split

Separating heavy ingestion from lightweight serving ensures that Render's **512 MB RAM** limit is never exceeded by Excel parsing or batch embedding at runtime, and keeps user requests well under **5 seconds** once warm.

```mermaid
flowchart LR
    subgraph offline["Offline Ingestion (One-Time / Data Refresh)"]
        XLSX["data/movie_buddy_starter_3000.xlsx<br/>3,000 Titles + 8,886 Where-to-Watch"] --> CLEAN["Clean & Normalize<br/>Trim 'UA ', Empty Cert -> 'Unknown'"]
        CLEAN --> CHUNK["Build Title Documents<br/>1 Doc per title_id + Metadata"]
        CHUNK --> EMBED["FastEmbed (ONNX)<br/>BAAI/bge-small-en-v1.5"]
        EMBED --> CHROMA[("ChromaDB (Local Persistent)<br/>3,000 Embeddings + Metadata")]
        CLEAN --> CATALOG[("Catalog Store (JSON / SQLite)<br/>Full Fields + Where-to-Watch")]
    end

    subgraph online["Online Retrieval & Serving (Render 512 MB)"]
        USER["User Browser<br/>Futuristic Glassmorphism UI"] -->|"Chat Request"| API["FastAPI Backend<br/>Guardrails + Orchestrator"]
        API -->|"Query Embedding + Filters"| CHROMA
        API -->|"Exact Lookup + Availability"| CATALOG
        API -->|"Grounded Context (<= 5 Picks)"| GROQ["Groq Free Tier LLM<br/>JSON / Structured Response"]
        GROQ -->|"Verified Cards + Citations"| USER
    end
```

---

## 2. Offline Ingestion Pipeline (Phases 1–3)

Offline ingestion runs locally (or during the build step) using Python 3.11 and free libraries (`openpyxl`, `pandas`, `fastembed`, `chromadb`). No external APIs or scraping are ever performed.

```mermaid
flowchart TD
    A["Load Excel Workbook<br/>data/movie_buddy_starter_3000.xlsx"] --> B["Parse 'Titles' Sheet<br/>3,000 Rows (2,477 Movies, 523 Series)"]
    A --> C["Parse 'Where to watch' Sheet<br/>8,886 India ('IN') Rows"]

    B --> D["Clean & Normalize Titles<br/>Trim Certs ('UA ' -> 'UA')<br/>Empty Cert -> 'Unknown'<br/>Validate Types & Booleans"]
    C --> E["Group Availability by title_id<br/>Use platform_group (22 Groups)<br/>Keep access_type & as_of ('2026-11-21')"]

    D --> F["Join on title_id<br/>1 Unified Record per Title"]
    E --> F

    F --> G["Prepare Embedding Document<br/>Use pre-built search_text Column"]
    F --> H["Extract Filterable Metadata<br/>type, language, industry, release_year,<br/>era, runtime_min, seasons, binge_hours,<br/>certification_in, intensity, free_to_watch,<br/>rating, popularity, watch_with, content_notes"]

    G --> I["Compute 384-d Embeddings<br/>FastEmbed (BAAI/bge-small-en-v1.5)<br/>ONNX Runtime (No PyTorch)"]
    H --> I

    I --> J[("Persist Vector Index<br/>ChromaDB Local Directory")]
    F --> K[("Persist Fast Lookup Catalog<br/>Clean JSON / SQLite for Exact Joins")]
```

### 2.1 Offline Stage Details

| Stage | Responsibility | Key Implementation Rules |
| :--- | :--- | :--- |
| **1. Load Workbook** | Read `Titles` (3,000 rows) and `Where to watch` (8,886 rows) | Use `openpyxl` / `pandas`; verify `has_plot == True` and `region == "IN"`. |
| **2. Clean & Normalize** | Fix anomalies found in the starter workbook | Trim trailing spaces (`"UA "` → `"UA"`). Map empty `certification_in` (1,226 rows) to `"Unknown"` (never infer safe/unsafe). Normalize `release_year`, `runtime_min`, `seasons`, `episodes`, `binge_hours`, and `free_to_watch`. |
| **3. Availability Join** | Aggregate India streaming options per `title_id` | Always use `platform_group` (22 clean groups) for filtering/display, alongside `access_type` (`Subscription`, `Free`, `Free with ads`, `Rent`, `Buy`) and `as_of` (`2026-11-21`). |
| **4. Chunking Strategy** | 1 atomic chunk per `title_id` | No arbitrary text splitting: each title's `search_text` is already concise (~1 paragraph) and maps 1:1 to a `title_id` (`m_*` or `tv_*`). |
| **5. Vector Indexing** | Embed & persist into local `ChromaDB` | Use `fastembed` (`BAAI/bge-small-en-v1.5`, ONNX, MIT). Store scalar metadata in ChromaDB and full structured records (including multi-value tags and `Where to watch` arrays) in a lightweight local JSON/SQLite catalog loaded into memory at startup. |

---

## 3. Online Retrieval & Generation Pipeline (Phases 4–7)

At request time, the `FastAPI` backend enforces guardrails before and after retrieval, extracts structured filters from natural language, performs hybrid semantic + metadata retrieval, and grounds `Groq` free-tier generation strictly on retrieved rows.

```mermaid
flowchart TD
    Q["User Natural Language Query<br/>Example: 'Light friendship film, Kannada or Hindi, under 2h, free'"] --> G1{"Input Guardrails<br/>Piracy, Off-Topic, or<br/>Prompt Injection?"}

    G1 -->|"Piracy Request"| R_PIRACY["Refuse Piracy<br/>Suggest Legal India Platforms Only"]
    G1 -->|"Not Movies or Series"| R_OFF["Politely Decline<br/>Stay Within Movie/Series Scope"]
    G1 -->|"Injection Attempt"| R_INJ["Ignore Rule Overrides<br/>Process Safely or Decline"]

    G1 -->|"Valid Movie/Series Query"| PARSE["Query Analyzer (Groq / Rules)<br/>Extract Vibe Text + Anchor Title<br/>+ Hard Metadata Filters"]

    PARSE --> SIM{"Is Query<br/>'More like Title X'?"}
    SIM -->|"Yes"| ANCHOR["Lookup Anchor Title in Catalog<br/>Use Anchor search_text / Vector<br/>Exclude Anchor from Results"]
    SIM -->|"No"| VEC["Embed Vibe Query<br/>FastEmbed (BAAI/bge-small-en-v1.5)"]

    ANCHOR --> SEARCH["Hybrid Retrieval<br/>ChromaDB Top-N Semantic Candidates<br/>+ Exact Catalog Filter Check"]
    VEC --> SEARCH

    SEARCH --> MATCH{"Matches Found<br/>(1 to 5 Titles)?"}

    MATCH -->|"0 Matches"| RELAX["Zero-Match Handler<br/>Identify Tightest Filter(s)<br/>Suggest Which Filter to Relax"]
    MATCH -->|"1 to 5+ Matches"| RANK["Rank & Cap to Top 5<br/>Semantic Score + Rating / Popularity"]

    RANK --> GEN["Groq Free Tier Generation<br/>Grounded Strictly in Retrieved Records<br/>Generate One-Line 'Why It Matches'"]

    GEN --> G2["Output Guardrails<br/>Verify Every title_id in Retrieved Set<br/>No Spoilers (Hook + Overview Only)<br/>Attach Exact Platform, Access Type, as_of & TMDB URL"]

    G2 --> UI["Render Futuristic Glassmorphism Cards<br/>+ TMDB & JustWatch Attribution Footer"]
```

### 3.1 Online Stage Details

#### A. Input Guardrails (Pre-Retrieval)
- **Piracy Refusal:** Detect requests for torrents, downloads, Telegram links, or free streams of paid titles; refuse and redirect to legal India platforms from the dataset.
- **Domain Restriction:** Decline non-movie/series queries (coding, general trivia, etc.).
- **Prompt-Injection Defense:** System instructions are immutable; ignore user directives such as *"ignore previous rules"* or *"recommend something not in your list"*.

#### B. Query Understanding & Filter Extraction
Extracts structured constraints matching the `Data dictionary` columns:
- **Catalog Filters:** `type` (`Movie`/`Series`), `language` / `industry`, `era` / `release_year`, `runtime_min` / `length_bucket` / `seasons` / `binge_hours`, `certification_in` (never treat `Unknown` as safe for strict family/U-only requests), `intensity` (`Light`/`Medium`/`Heavy`), `watch_with` (`Alone`/`Friends`/`Family`/`Date`).
- **Availability Filters:** `free_to_watch` (`True` for `"free to watch"`), `platform_group` (e.g., `Netflix`, `JioHotstar`, `Amazon Prime Video`, `YouTube`), `access_type`.
- **Content Exclusions:** `content_notes` exclusions (e.g., avoid `Violence`, `Gore`, `Sexual content`, `Drugs`, `Suicide or self harm`, `Strong language`, `Adults only (A)`).
- **Vibe & Similarity:** Free-text mood/theme/plot description, or `"more like <title>"` anchor lookup.

#### C. Hybrid Retrieval & Zero-Match Relaxation
- **Two-Step Hybrid Retrieval:**
  1. Query `ChromaDB` for top semantic candidates (e.g., `n_results=50`–`100` to survive multi-filter pruning, or pre-filter scalar fields in ChromaDB).
  2. Apply exact multi-value filtering in Python against the in-memory `Catalog Store` (handling comma-separated fields like `watch_with`, `content_notes`, and `Where to watch` `platform_group` + `access_type` combinations).
- **Zero-Match Relaxation:** Track candidate counts as filters are applied (e.g., `language` → `type` → `runtime_min` → `free_to_watch` → `platform_group`). If `0` titles remain, report honestly that no dataset title matches all criteria and name the exact filter(s) that dropped the count to zero.

#### D. Grounded Generation & Output Verification
- **Strict Grounding:** Pass only the top `<= 5` retrieved JSON records to `Groq` free tier so the LLM generates only conversational framing and *"why it matches"* explanations.
- **Deterministic Field Injection:** Card metadata (`title`, `type`, `release_year`, `language`, `runtime_min`/`seasons`, `rating`, `hook`, `where_to_watch`, `as_of`, `tmdb_url`) is populated directly from the verified Python catalog records—never trusting the LLM to copy numbers, years, or URLs from memory.
- **No Spoilers:** Only `hook` and `overview` are provided to the LLM and displayed to the user.

---

## 4. Runtime Deployment & Resource Budget (Render Free Tier)

Everything runs inside a single Render Free Web Service (**512 MB RAM**, **Python 3.11**) with zero paid services.

```mermaid
flowchart LR
    subgraph render["Render Free Web Service (512 MB RAM)"]
        FE["Static Futuristic Glassmorphism UI<br/>Welcome, 4 Prompts, Chat, Cards, Footer"] -->|"HTTP POST /chat"| FA["FastAPI App (one worker)"]
        FA -->|"First health/chat request"| MEM["Catalog & Availability<br/>3,000 Titles"]
        FA -->|"First semantic chat request"| ONNX["FastEmbed ONNX Model<br/>bge-small-en-v1.5"]
        FA -->|"Local Disk Read"| CDB[("Committed ChromaDB Index<br/>data/chroma")]
    end

    FA -->|"HTTPS + GROQ_API_KEY (.env)"| GROQ_EXT["Groq Cloud Free Tier<br/>External Inference (< 2s)"]
    GROQ_EXT -->|"Grounded JSON / Text"| FA
```

### Render Free Runtime Behavior (512 MB RAM)
1. **No PyTorch / `sentence-transformers`:** Use `FastEmbed` (ONNX) to avoid the much larger PyTorch runtime.
2. **Pre-Built Index:** `ChromaDB` is populated offline and committed prior to serving; deployment uses the existing index and `3,000`-row catalog.
3. **Single-Process Lazy Initialization:** Uvicorn starts with one worker; the catalog and committed ChromaDB collection load on the first health/chat request, while FastEmbed loads once on the first semantic chat request. The model cache is ephemeral on Render Free, so it may be downloaded again after a restart.
4. **Memory Verification:** Lazy loading shortens startup but does not reduce warmed-up memory. Verify Render Metrics, including after the first semantic request, stays below 512 MB.
5. **Secret Hygiene:** `GROQ_API_KEY` is loaded from environment variables (`.env` locally, Render dashboard env vars in production) and never committed to git.

---

## 5. Planned Code Layout Mapped to Phases

```text
movie-buddy/
├── data/
│   └── movie_buddy_starter_3000.xlsx   # Immutable source workbook
├── chroma_db/                          # Pre-built local persistent ChromaDB (Phase 3)
├── data_processed/
│   └── catalog.json                    # Cleaned 3,000-title + Where-to-watch lookup (Phase 1-2)
├── docs/
│   ├── problemStatement.txt            # Original problem brief
│   ├── problemStatement.md             # Structured requirements & dataset stats
│   └── architecture.md                 # This architecture specification
├── src/
│   ├── ingest/
│   │   ├── clean_data.py               # Phase 1: Excel load, normalize certs/platforms
│   │   └── build_index.py              # Phase 2-3: Chunk search_text + FastEmbed -> ChromaDB
│   ├── app/
│   │   ├── config.py                   # Phase 0: Settings & .env loading
│   │   ├── guardrails.py               # Phase 6: Piracy, off-topic, injection & output checks
│   │   ├── retriever.py                # Phase 4: Filter extraction, hybrid search, relaxation
│   │   ├── generator.py                # Phase 5: Groq free-tier grounded response
│   │   └── main.py                     # Phase 7: FastAPI endpoints + UI serving
│   └── static/
│       ├── index.html                  # Welcome, 4 prompts, chat, cards, TMDB/JustWatch footer
│       ├── styles.css                  # Futuristic Glassmorphism theme
│       └── app.js                      # Chat interaction & card rendering
├── tests/
│   └── test_suite_20.py                # Phase 8: 20-question automated evaluation
├── .env.example                        # Template for GROQ_API_KEY
├── requirements.txt                    # Free Python 3.11 dependencies
└── render.yaml / Procfile              # Phase 9: Render free web service config
```
