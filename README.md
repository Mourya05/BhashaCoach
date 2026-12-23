# BhashaCoach

A mobile-first, voice-enabled AI micro-learning tutor for Bharat. BhashaCoach teaches practical career skills—**Spoken English & Tenses**, **Interview Self-Intro**, and **Excel Basics & VLOOKUP**—through natural code-mixed Indian languages (**Hinglish, Tenglish, Tanglish, Marathi, and Indian English**), backed by persistent multi-session memory, a visible Mistake Notebook, and a 3-tier regional Indian TTS pipeline.

**Live App:** [https://bhashacoach.onrender.com](https://bhashacoach.onrender.com)  
**Health Check:** [https://bhashacoach.onrender.com/health](https://bhashacoach.onrender.com/health)

> **Cold-start note:** Hosted on Render's free tier (Singapore). If the container has been idle for 15+ minutes, the first request takes ~20–30 seconds to wake up.

---

## Key Features

* **Code-Mixed Regional Tutoring:** Teaches in Hinglish, Tenglish, Tanglish, Marathi, or Indian English while keeping technical terms and grammar examples crisp and readable.
* **Tool-Calling Tutor Agent (`v3_optimized`):** Powered by `gemini-3.5-flash-lite` with structured tools for `fetch_micro_lesson`, `generate_3q_quiz`, `log_user_mistake`, and `adjust_difficulty`, guarded against off-topic drift.
* **Multi-Session Chat with Shared Long-Term Memory:** Separate chat threads per topic or drill so conversations stay uncluttered, while XP, skill level, daily streak, and the **Mistake Notebook** persist across all sessions.
* **3-Tier Regional Indian Voice Engine (`/tts`):**
  1. **Tier 1 — Sarvam AI (`bulbul:v4-flash`):** HTTP streaming MP3 synthesis with conversational Indian personas (automatic fallback to `bulbul:v3`).
  2. **Tier 2 — Gemini 3.8 Flash-Lite TTS (`gemini-3.8-flash-lite-tts`):** Style-directed neural audio via `speech_metadata`, protected by a 5-minute `429` circuit breaker.
  3. **Tier 3 — `edge-tts` (`>=7.3.1`):** Silent last-resort fallback so audio never breaks.
  * **Native-Script Normalization:** Chat stays in Romanized Hinglish/Tenglish/Tanglish for fast reading, while `/tts` transliterates Indic words to native Unicode script (Devanagari, Telugu, Tamil) and preserves English words in Latin script for authentic mid-sentence pronunciation.
  * **Zero Browser-Voice Fallback:** Uses a single gesture-unlocked `HTMLAudioElement` for seamless **Auto-Voice**, **Listen**, and **Voice Call Mode**, plus LRU caching for both transliteration and audio payloads.
* **Supabase Email-Verified Auth:** GoTrue REST authentication over a shared `httpx.AsyncClient` with email verification links, automatic token refresh, password visibility toggles, and a 5-minute in-memory token verification cache.
* **Persistent Postgres + Local SQLite Fallback:** Runs on Supabase Postgres (`ap-southeast-1`, Supavisor Transaction Pooler compatible via `psycopg_pool` with `prepare_threshold=None` and Row Level Security enabled on all tables), with automatic SQLite WAL fallback for offline development and isolated evaluations.
* **Built-In Observability:** Emits `Server-Timing` (`db`, `llm`, `norm`, `synth`, `total`), `X-TTS-Engine`, `X-TTS-Script-Mode`, and `X-TTS-Fallback-Reason` headers on API responses, plus an optional Dev Telemetry toggle in the UI.

---

## Architecture

```text
Mobile-First Web UI (Vanilla HTML/CSS/JS, 460px shell, shared HTMLAudioElement)
        │
        ▼
FastAPI Backend (Render · Singapore)
  ├── Auth Layer (app/auth.py)
  │     └── Supabase GoTrue REST API (Email verification, JWT refresh, TTL cache)
  ├── Tutor Agent (app/agent.py + app/tools.py + app/guardrails.py)
  │     └── Gemini 3.5 Flash-Lite (v3_optimized prompt + 4 curriculum/memory tools)
  ├── 3-Tier Voice Pipeline (app/tts.py)
  │     ├── Native-Script Transliteration (Gemini 3.5 Flash-Lite + LRU cache)
  │     └── Sarvam bulbul:v4-flash Stream ──► Gemini 3.8 Flash-Lite TTS ──► Edge-TTS
  └── Dual-Backend Persistence (app/db.py)
        ├── Production: Supabase Postgres (ap-southeast-1, psycopg_pool, RLS enabled)
        └── Local / Evals: SQLite WAL (automatic fallback via BHASHACOACH_FORCE_SQLITE=1)
```

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, `httpx` (persistent singleton client) |
| **LLM & Transliteration** | Google `google-genai` SDK (`gemini-3.5-flash-lite`) |
| **Voice / TTS** | Sarvam AI (`bulbul:v4-flash` / `bulbul:v3`), `gemini-3.8-flash-lite-tts`, `edge-tts>=7.3.1` |
| **Auth** | Supabase Auth (GoTrue REST API, email confirmation, JWT Bearer auth) |
| **Database** | Supabase Postgres (`psycopg[binary]`, `psycopg-pool`, RLS) + SQLite WAL fallback |
| **Frontend** | Vanilla HTML, CSS, JavaScript (zero build step, zero external UI frameworks) |
| **Deployment** | Render Web Service (`ap-southeast-1` aligned with Supabase Singapore) |

---

## Project Structure

```text
BhashaCoach/
├── app/
│   ├── main.py         # FastAPI routes, lifespan, auth middleware, Server-Timing headers
│   ├── agent.py        # v3_optimized tutor loop, session-aware context, tool dispatch
│   ├── tools.py        # Micro-lesson, 3Q quiz, mistake logging, and difficulty tools
│   ├── tts.py          # Native-script normalizer + 3-tier TTS engine & circuit breakers
│   ├── auth.py         # Supabase GoTrue REST client & token verification cache
│   ├── db.py           # Dual Postgres/SQLite layer, migrations, RLS setup, session CRUD
│   └── guardrails.py   # Input/output safety and curriculum scope checks
├── static/
│   ├── index.html      # Auth screens, Home Hub, Coach Chat, Voice Overlay, Mistake Notebook
│   ├── styles.css      # Dark mobile-first styling
│   └── app.js          # Multi-session state, gesture-unlocked audio playback, auth callback
├── evals/
│   └── run_evals.py    # Isolated SQLite evaluation harness for the tutor agent
└── requirements.txt
```

---

## Core API Endpoints

| Method & Path | Purpose |
| :--- | :--- |
| `GET /health` | Database ping (`SELECT 1`) returning active backend (`postgres` or `sqlite`) |
| `POST /auth/{signup,login,resend,refresh,logout}` | Supabase email-verified auth flows |
| `GET /auth/me` | Verifies JWT, syncs user profile/streak, returns initial app snapshot |
| `GET /profile`, `POST /preferences` | Fetch profile/progress and update language, topic goal, or voice gender |
| `GET/POST /sessions`, `PATCH/DELETE /sessions/{id}` | Create, list, rename, and delete isolated chat sessions |
| `GET /sessions/{id}/messages` | Load message history for a specific session |
| `POST /chat`, `POST /voice` | Run a text or voice tutor turn inside a session and return updated profile deltas |
| `POST /tts` | Native-script normalized speech synthesis via the 3-tier engine |
| `POST /mistakes/{id}/resolve` | Mark a logged mistake as fixed (+20 XP) |

---

## Local Setup

### 1. Clone and install dependencies
```bash
git clone [https://github.com/Mourya05/BhashaCoach.git](https://github.com/Mourya05/BhashaCoach.git)
cd BhashaCoach
python -m venv .venv
source .venv/bin/activate  # On Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure environment variables
Create a `.env` file in the project root:

```env
# Required
GEMINI_API_KEY=your_gemini_api_key
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=sb_publishable_...

# Recommended for production persistence (use Supabase Transaction Pooler port 6543)
# Omit locally to fall back to SQLite WAL automatically
DATABASE_URL=postgresql://postgres.<project-ref>:<password>@[aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres](https://aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres)

# Required for production verification redirects
APP_URL=http://localhost:8000

# Optional: enables Tier 1 Sarvam AI regional streaming voices
SARVAM_API_KEY=your_sarvam_api_key
TTS_PRIMARY=sarvam
```

### 3. Configure Supabase Auth URLs
In your Supabase Dashboard under **Authentication → URL Configuration**:
* **Site URL:** `https://bhashacoach.onrender.com` (or `http://localhost:8000` for local-only dev)
* **Redirect URLs:** add `http://localhost:8000`, `http://localhost:8000/**`, `https://bhashacoach.onrender.com`, and `https://bhashacoach.onrender.com/**`
* Under **Authentication → Providers → Email**, enable **Confirm email**.

### 4. Run the server
```bash
uvicorn app.main:app --reload --port 8000
```
Open [http://localhost:8000](http://localhost:8000) and verify [http://localhost:8000/health](http://localhost:8000/health).

---

## Running Evaluations

The eval harness automatically sets `BHASHACOACH_FORCE_SQLITE=1` before importing `app`, ensuring benchmark runs never write test records into production Postgres:

```bash
python -m evals.run_evals
```

---

## Deployment (Render)

1. Connect the repository to a Render **Web Service** in **Singapore** (co-located with Supabase `ap-southeast-1`).
2. **Build Command:** `pip install -r requirements.txt`
3. **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. **Health Check Path:** `/health`
5. Set `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `DATABASE_URL` (IPv4 Transaction Pooler URI), `APP_URL=https://bhashacoach.onrender.com`, and `SARVAM_API_KEY` in Render Environment Variables.