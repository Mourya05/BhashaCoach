# BhashaCoach — Hinglish Micro-Learning & Retention Agent

A mobile-first (<6KB frontend), voice-enabled AI tutor built for Tier-2/3 Indian learners on budget Android phones. Features persistent SQLite memory, deterministic tool calling, zero-token input guardrails, and an automated evaluation harness.

**Live Demo:** `https://bhashacoach.onrender.com/`

---

## Eval Benchmark (`v1_baseline` vs `v3_optimized`)

Evaluated on a 15-case Hinglish dataset (`evals/dataset.json`) covering phonetic typos, code-switching, mistake logging, negative quiz triggers, and adversarial/off-topic prompts.

| Metric | `v1_baseline` | `v3_optimized` | Delta |
| :--- | :---: | :---: | :---: |
| **Tool Calling Accuracy** | 66.7% | **100.0%** | +33.3% |
| **Word-Count Compliance (≤85w)** | 100.0% | **100.0%** | — |
| **Guardrail Accuracy** | 100.0% | **100.0%** | — |
| **Hinglish Naturalness (1–5)** | 4.91 | **5.00** | +0.09 |
| **Pedagogical Clarity (1–5)** | 2.91 | **4.09** | +1.18 |
| **P50 / P95 Latency (ms)** | 3794 / 8477 | **2390 / 3724** | **-56% P95** |
| **Est. Cost / 1,000 Turns** | ₹8.85 | **₹10.26** | +₹1.41* |

*\*Cost increased by ₹1.41 per 1,000 turns (~1 paisa/turn) because `v3_optimized` reliably executes tool-calling roundtrips instead of skipping them.*

---

## Root-Cause Failure Analysis (Why `v3` Beat `v1`/`v2`)

Rather than blindly re-rolling prompts, we inspected the 6 failed cases in `v2_structured` (60.0% tool accuracy, 10.3s P95 latency) and fixed three specific failure modes:

1. **Tool Schema Mismatch & Parametric Laziness:** The prompt referenced `log_user_mistake`, while the Python wrapper exposed `_log_user_mistake`. Even when matched, the model answered VLOOKUP and interview questions from parametric memory instead of calling `fetch_micro_lesson`. **Fix:** Aligned clean tool names and enforced mandatory tool-first rules in `v3_optimized`.
2. **Hallucinated State Mutation:** On `level_up_10`, the model replied *"tera level ek notch up karta hoon"* with `tools: []`—leaving the SQLite `skill_level` unchanged. **Fix:** Explicit rule prohibiting level-change claims without invoking `adjust_difficulty`.
3. **Mobile Latency Bottleneck:** Default thinking depth on `gemini-3.5-flash-lite` pushed P95 latency to 10.3s—unusable on flaky 4G. **Fix:** Set `thinking_config={"thinking_level": "minimal"}`, cutting P95 latency to 3.72s.

---

## Architecture

- **Memory (`app/db.py`):** SQLite in WAL mode storing compact user profiles (`skill_level`, `streak_days`, `total_cost_paise`) and unresolved mistakes—injected as a compressed `[USER MEMORY]` block to keep prompt tokens low.
- **Deterministic Tools (`app/tools.py`):** `fetch_micro_lesson`, `generate_3q_quiz`, `log_user_mistake`, and `adjust_difficulty` (with `user_id` bound server-side).
- **Guardrails (`app/guardrails.py`):** Sub-millisecond regex pre-filter blocking abuse and off-topic queries (IPL scores, crypto, dating) at ₹0.00 token cost, plus an 85-word output ceiling for small screens.
- **Voice & Mobile UI (`static/index.html`, `app/main.py`):** Zero-framework HTML/JS (<6KB) with Hinglish voice-note transcription via Gemini native audio and a live latency/paise telemetry bar.

---

## Run Locally

```bash
git clone https://github.com/Mourya05/BhashaCoach.git
cd BhashaCoach
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
echo "GEMINI_API_KEY=your_key_here" > .env

# Start server
uvicorn app.main:app --reload

# Run eval benchmark
python -m evals.run_evals