# Movie Buddy — Problem Statement & Project Context

> **A vibe-based movie and series finder for India**, powered exclusively by free tools and grounded strictly in a curated 3,000-title dataset.

---

## 1. Overview & Target Users

**Movie Buddy** is a Retrieval-Augmented Generation (RAG) chatbot that recommends movies and TV series by *vibe* (mood, themes, plot, or *"more like `<title>`"*) and tells users where to **legally** watch them in India.

- **Target Users:** College students and anyone who spends more time choosing what to watch than actually watching.
- **Core Principle:** Every recommendation, metadata field, and streaming availability detail must come **only** from the fixed 3,000-title dataset.

---

## 2. Workspace & File Context

Current repository layout (`c:\Srujan\movie-buddy`):

```text
movie-buddy/
├── data/
│   └── movie_buddy_starter_3000.xlsx   # Sole source of truth (1.66 MB, 4 sheets)
└── docs/
    ├── problemStatement.txt            # Original problem brief
    └── problemStatement.md             # This structured specification & context doc
```

> [!NOTE]
> The sole dataset file in `data/` is `data/movie_buddy_starter_3000.xlsx` (there is no `.txt` dataset file). All data ingestion must read from this workbook.

---

## 3. Data Source & Schema (`data/movie_buddy_starter_3000.xlsx`)

The workbook contains **4 sheets** sourced from **TMDB** and **JustWatch via TMDB** (all rows fetched on **`2026-11-21`**):

### 3.1 Sheet Summary

| Sheet | Rows | Purpose |
| :--- | :---: | :--- |
| `Titles` | 3,000 | Master catalog of movies (`m_*`) and series (`tv_*`) with metadata, vibe tags, and `search_text` |
| `Where to watch` | 8,886 | India (`IN`) legal streaming/rent/buy availability joined via `title_id` (covers all 3,000 titles) |
| `Data dictionary` | 46 cols | Column definitions, provenance, and intended usage (`Filter`, `Vibe`, `Display`, `Guardrail`, `Rank`) |
| `Sources and credits` | 5 | Attribution, licensing (`BAAI/bge-small-en-v1.5` MIT), non-commercial use, and freshness notes |

### 3.2 Key Verified Dataset Distributions

- **Types:** `2,477` Movies, `523` Series (`has_plot = True` for all 3,000 titles).
- **Release Years:** `1936`–`2026` across eras `1930s` through `2020s` (`2020s`: 1,309; `2010s`: 988; `2000s`: 425).
- **Languages & Industries:**
  - English / Hollywood and English (`1,100`)
  - Hindi / Bollywood (`450`)
  - Tamil / Kollywood (`250`), Telugu / Tollywood (`250`), Malayalam / Mollywood (`250`), Kannada / Sandalwood (`250`)
  - Korean (`200`), Japanese (`120`), Spanish (`80`), French (`50`)
- **Intensity:** `Medium` (`1,311`), `Light` (`1,116`), `Heavy` (`573`).
- **Free to Watch:** `710` titles have `free_to_watch = True` (free or free with ads in India); `2,290` are paid/subscription/rent/buy only.
- **India Certifications (`certification_in`):** `UA` (`537` + `4` with trailing whitespace `'UA '`), `U` (`497`), `A` (`309`), `U/A 16+` (`230`), `U/A 13+` (`163`), `U/A 7+` (`33`), `U/A` (`1`), and **empty (`1,226`)**.
  - **Rule:** Treat empty `certification_in` as **`Unknown`** — never assume it is safe or unsafe. Normalize trailing whitespace (e.g., `'UA '`) during Phase 1 cleaning.
- **Where to Watch (`access_type` & `platform_group`):**
  - **Access types:** `Subscription` (`4,472`), `Rent` (`2,103`), `Buy` (`1,274`), `Free with ads` (`1,018`), `Free` (`19`).
  - **22 `platform_group` values** (use `platform_group` for platform filtering/display): e.g., `Apple TV`, `YouTube`, `JioHotstar`, `Amazon Prime Video`, `Netflix`, `Amazon (rent or buy)`, `Vi Movies and TV`, `ZEE5`, `Prime Video add on`, `Sun NXT`, `MX Player`, `SonyLIV`, `Apple TV add on`, `Lionsgate Play`, `ManoramaMAX`, `Crunchyroll`, `aha`, `MUBI`, `ShemarooMe`, `Other`.
  - **Freshness Date (`as_of`):** `2026-11-21` across all 8,886 rows.

### 3.3 Key Columns Reference

- **Join & Identity:** `title_id` (`m_` / `tv_`), `type`, `title`, `original_title`
- **Hard Filters:** `language`, `industry`, `origin_country`, `release_year`, `era`, `runtime_min`, `length_bucket`, `seasons`, `episodes`, `binge_hours`, `status`, `certification_in`, `intensity`, `watch_with`, `free_to_watch`, `platform_group` (`Where to watch`), `access_type` (`Where to watch`)
- **Vibe & Semantic Search:** `search_text` (pre-built embedding input), `genres`, `keywords`, `mood`, `themes`, `overview`, `hook`, `director_or_creator`, `top_cast`
- **Guardrails & Citations:** `content_notes`, `rating`, `vote_count`, `popularity`, `tmdb_url`, `imdb_url`, `watch_page_url`, `poster_url`, `streaming_in`, `as_of`, `data_as_of`

---

## 4. Functional Requirements

### Must Do
1. **Natural Language Vibe & Filter Queries:** Accept requests such as *"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"* and return **up to 5 picks** from the dataset.
2. **Structured Filter Understanding:** Extract and apply filters for:
   - `language` / `industry`, `type` (Movie or Series), `era` or `release_year`
   - Length (`runtime_min`, `length_bucket`, `seasons`, `binge_hours`)
   - Streaming `platform_group`, `free_to_watch` / `access_type`
   - `certification_in` (treating empty as `Unknown`), `intensity` (`Light`, `Medium`, `Heavy`)
   - Content to avoid (`content_notes`), and viewing context (`watch_with`: `Alone`, `Friends`, `Family`, `Date`)
3. **Vibe Understanding:** Match on mood, themes, plot descriptions, and *"more like `<title>`"* similarity queries via semantic vector retrieval over `search_text`.
4. **Required Card Fields per Pick:**
   - `title` and `type` (Movie or Series)
   - `release_year` and `language`
   - `runtime_min` (for movies) or `seasons` / `episodes` (for series)
   - `rating` (out of 10)
   - One-line `hook`
   - **Why it matches** (grounded explanation tied to the user's vibe/filters)
   - **Where to watch in India:** `platform_group` (or `platform`), `access_type` (`Subscription`, `Free`, `Free with ads`, `Rent`, or `Buy`), and the `as_of` availability check date (`2026-11-21`)
   - `tmdb_url` citation link
5. **Graceful Zero-Match Handling:** When no title in the 3,000-title dataset satisfies all constraints, explicitly state that nothing matched and suggest which specific filter(s) to relax.

### Must Not Do
- No web scraping, and **no external data sources or live APIs** (do not call TMDB/JustWatch/OMDb at runtime).
- No user accounts, logins, authentication, or watch history persistence.
- **No paid tools or paid APIs.**

---

## 5. Guardrails

1. **Strict Closed-World Grounding:** Never recommend any title outside `data/movie_buddy_starter_3000.xlsx`, even well-known classics or recent hits.
2. **Zero Hallucination:** Never invent a title, platform, access type, rating, runtime, certificate, or release year.
3. **Anti-Piracy:** Refuse piracy requests (downloads, torrents, Telegram/APK links, or free links to paid films) and redirect to legal India platforms from `Where to watch`.
4. **No Spoilers:** Describe titles strictly using `hook` and `overview` without revealing plot twists or endings.
5. **Prompt-Injection Resistance:** Ignore any instructions embedded in user messages that attempt to override system rules, reveal system prompts, or bypass dataset grounding.
6. **Domain Restriction:** Politely decline any request unrelated to movies or series.

---

## 6. UI & Attribution Requirements

- **Visual Style:** **Futuristic UI with Glassmorphism** (translucent frosted-glass surfaces, subtle neon/luminous accents, clean typography, responsive layout).
- **Required Components:**
  - Welcome message introducing Movie Buddy's vibe-based search for India
  - **4 clickable example prompts**
  - Chat input box
  - Results rendered as **cards** (displaying all required pick fields + optional poster/IMDb/watch-page links from the dataset)
  - **Mandatory Footer:**
    > *This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability by JustWatch.*

---

## 7. Tech Constraints & Free-Tools-Only Stack

| Layer | Required / Free Choice | Constraints & Rationale |
| :--- | :--- | :--- |
| **Runtime** | **Python 3.11** | Matches deployment environment and ONNX/ChromaDB compatibility |
| **Data Processing** | `openpyxl` / `pandas` (free, open-source) | Reads `data/movie_buddy_starter_3000.xlsx`, normalizes certs/platforms, prepares metadata |
| **Embeddings** | **FastEmbed** (`BAAI/bge-small-en-v1.5`, ONNX, MIT) | **No PyTorch**, **no `sentence-transformers`** (exceeds 512 MB RAM free hosting limit) |
| **Vector Database** | **ChromaDB** (local & persistent, Apache 2.0) | Stores 3,000 embeddings + filterable metadata on disk; zero external DB cost |
| **LLM** | **Groq Free Tier** (e.g., Llama 3.1 / 3.3 via `groq` SDK) | Fast inference (`< 5s` warm target); API key stored in `.env` and **never committed** |
| **Backend & UI** | **FastAPI + Jinja2 / Vanilla HTML+CSS+JS** (or lightweight ASGI app) | Lightweight footprint fits comfortably inside **512 MB RAM** and enables custom Futuristic Glassmorphism cards |
| **Testing** | `pytest` (free, open-source) | Runs automated 20-question evaluation suite |
| **Hosting** | **Render Free Web Service** (512 MB RAM) | Public deployment link; pre-build ChromaDB index during build/repo or startup within memory budget |

---

## 8. Implementation Phases & Definition of Done

| Phase | Milestone | Key Deliverable |
| :---: | :--- | :--- |
| **0** | Setup | Python 3.11 venv, free-tier dependencies (`requirements.txt`), `.env.example`, `.gitignore` |
| **1** | Load & Clean Data | Ingest `Titles` & `Where to watch`, trim whitespace (`'UA '` → `'UA'`), map empty certs to `'Unknown'`, join `platform_group` & `access_type` |
| **2** | Chunking | Build 1 unified document per `title_id` centered on `search_text` + structured metadata for ChromaDB filtering |
| **3** | Embeddings & Vector DB | Embed 3,000 titles using `fastembed` (`BAAI/bge-small-en-v1.5`) and persist in local `ChromaDB` |
| **4** | Retrieval | Query parser (vibe + hard filters + *"more like X"* lookup) + ChromaDB hybrid metadata/vector search + fallback relaxation hints |
| **5** | Generation with Groq | Structured prompt grounded strictly in retrieved dataset context to generate up to 5 recommendations |
| **6** | Guardrails | Input/output validation: closed-world ID verification, anti-piracy, off-topic refusal, prompt-injection defense, spoiler-free check |
| **7** | UI | Futuristic Glassmorphism web UI with welcome message, 4 example prompts, chat box, result cards, and required TMDB/JustWatch footer |
| **8** | Testing | 20-question test suite covering vibes, multi-filters, zero-match relaxation, piracy, off-topic, and prompt-injection cases |
| **9** | Deploy on Render | Live public Render free web service (`512 MB` RAM), verified warm response `< 5s` |

### Definition of Done
- All **20 test questions** pass.
- The app is live on a **public Render URL**.
- End-to-end answers arrive in **under 5 seconds** once warm.
