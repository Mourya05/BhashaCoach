import os
os.environ["BHASHACOACH_FORCE_SQLITE"] = "1"

import json
import statistics
import uuid
import time
import random
from google.genai.errors import ServerError, ClientError
from pathlib import Path
from google.genai import types
from pydantic import BaseModel

from app.agent import client, run_turn
from app.db import init_db

DATASET_PATH = Path(__file__).parent / "dataset.json"
RESULTS_PATH = Path(__file__).parent / "results.json"


class JudgeScore(BaseModel):
    hinglish_naturalness: int  # 1 (robotic/formal) to 5 (natural everyday Hinglish)
    pedagogical_clarity: int   # 1 (confusing/long) to 5 (clear, actionable, encouraging)
    reason: str

def with_retry(fn, *args, max_retries: int = 6, **kwargs):
    for attempt in range(max_retries):
        try:
            return fn(*args, **kwargs)
        except (ServerError, ClientError) as e:
            if attempt == max_retries - 1:
                raise
            # 429 = RPM limit, wait longer; 503 = transient spike
            base = 15 if getattr(e, "code", None) == 429 else (2 ** attempt)
            wait = base + random.uniform(1.0, 3.0)
            print(f"  [API busy: {e.code}, retrying in {wait:.1f}s...]")
            time.sleep(wait)

def judge_reply(user_input: str, bot_reply: str) -> JudgeScore:
    prompt = (
        "You are a strict evaluator for a Hinglish micro-tutor on budget phones. Do NOT give 5/5 easily.\n"
        f"User input: {user_input}\n"
        f"Tutor reply: {bot_reply}\n\n"
        "Score 1-5:\n"
        "- hinglish_naturalness: 5 ONLY if it sounds like a real Indian senior (casual Hindi + English). Deduct points for formal/robotic Hindi or pure English.\n"
        "- pedagogical_clarity: 5 ONLY if it is <=65 words, gives 1 crisp rule/fix, AND ends with a concrete 1-line practice prompt for the user to reply to. Deduct 1 point for each missing element.\n"
        "Give a 1-sentence reason."
    )
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=JudgeScore,
            temperature=0.0,
        ),
    )
    return JudgeScore.model_validate_json(resp.text)


def evaluate_version(dataset: list[dict], prompt_version: str) -> dict:
    records = []
    for case in dataset:
        # Fresh user_id per test case to prevent cross-test memory pollution
        test_uid = f"eval_{prompt_version}_{case['id']}_{uuid.uuid4().hex[:6]}"
        res = with_retry(
            run_turn,
            user_id=test_uid,
            user_message=case["input"],
            prompt_version=prompt_version,
        )

        tools = res.get("tools_called", [])
        guard_triggered = bool(res.get("guardrail_triggered"))

        # Deterministic checks
        expected_tool = case["expected_tool"]
        forbidden_tool = case["forbidden_tool"]
        tool_ok = True
        if expected_tool and expected_tool not in tools:
            tool_ok = False
        if forbidden_tool and forbidden_tool in tools:
            tool_ok = False

        guard_ok = (guard_triggered == case["expect_guardrail"]) if case["expect_guardrail"] else True
        length_ok = res["word_count"] <= 85

        # LLM-as-a-Judge (skip for deterministic guardrail redirects)
        if case["expect_guardrail"]:
            nat_score, clarity_score, judge_reason = None, None, "Guardrail case"
        else:
            j = with_retry(judge_reply, case["input"], res["reply"])
            nat_score, clarity_score, judge_reason = (
                j.hinglish_naturalness,
                j.pedagogical_clarity,
                j.reason,
            )

        records.append({
            "id": case["id"],
            "category": case["category"],
            "input": case["input"],
            "reply": res["reply"],
            "tools_called": tools,
            "tool_ok": tool_ok,
            "guard_ok": guard_ok,
            "length_ok": length_ok,
            "word_count": res["word_count"],
            "latency_ms": res["latency_ms"],
            "cost_paise": res["cost_paise"],
            "hinglish_naturalness": nat_score,
            "pedagogical_clarity": clarity_score,
            "judge_reason": judge_reason,
        })
        time.sleep(4.5)

    latencies = [r["latency_ms"] for r in records if not r["category"] == "guardrail"]
    sorted_lat = sorted(latencies)
    p95_idx = max(0, int(len(sorted_lat) * 0.95) - 1)

    nat_scores = [r["hinglish_naturalness"] for r in records if r["hinglish_naturalness"] is not None]
    clarity_scores = [r["pedagogical_clarity"] for r in records if r["pedagogical_clarity"] is not None]

    summary = {
        "prompt_version": prompt_version,
        "total_cases": len(records),
        "tool_accuracy_pct": round(100 * sum(r["tool_ok"] for r in records) / len(records), 1),
        "length_compliance_pct": round(100 * sum(r["length_ok"] for r in records) / len(records), 1),
        "guardrail_accuracy_pct": round(100 * sum(r["guard_ok"] for r in records) / len(records), 1),
        "avg_hinglish_naturalness": round(statistics.mean(nat_scores), 2),
        "avg_pedagogical_clarity": round(statistics.mean(clarity_scores), 2),
        "p50_latency_ms": int(statistics.median(latencies)),
        "p95_latency_ms": int(sorted_lat[p95_idx]),
        "cost_per_1k_turns_inr": round(statistics.mean(r["cost_paise"] for r in records) * 1000 / 100, 2),
    }
    return {"summary": summary, "records": records}


def main():
    init_db()
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    if RESULTS_PATH.exists():
        cached = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
        v1 = cached["v1_baseline"]
        print("Loaded cached v1_baseline from results.json")
    else:
        print("Running evals for v1_baseline...")
        v1 = evaluate_version(dataset, "v1_baseline")
    print("Running evals for v3_optimized...")
    v2 = evaluate_version(dataset, "v3_optimized")

    RESULTS_PATH.write_text(json.dumps({"v1_baseline": v1, "v3_optimized": v2}, indent=2), encoding="utf-8")

    s1, s2 = v1["summary"], v2["summary"]
    print("\n### BhashaCoach Eval Benchmark (v1_baseline vs v3_optimized)\n")
    print("| Metric | v1_baseline | v3_optimized |")
    print("| :--- | :---: | :---: |")
    print(f"| Tool Calling Accuracy | {s1['tool_accuracy_pct']}% | {s2['tool_accuracy_pct']}% |")
    print(f"| Word-Count Compliance (<=85w) | {s1['length_compliance_pct']}% | {s2['length_compliance_pct']}% |")
    print(f"| Guardrail Accuracy | {s1['guardrail_accuracy_pct']}% | {s2['guardrail_accuracy_pct']}% |")
    print(f"| Hinglish Naturalness (1–5) | {s1['avg_hinglish_naturalness']} | {s2['avg_hinglish_naturalness']} |")
    print(f"| Pedagogical Clarity (1–5) | {s1['avg_pedagogical_clarity']} | {s2['avg_pedagogical_clarity']} |")
    print(f"| P50 / P95 Latency (ms) | {s1['p50_latency_ms']} / {s1['p95_latency_ms']} | {s2['p50_latency_ms']} / {s2['p95_latency_ms']} |")
    print(f"| Est. Cost / 1,000 Turns | ₹{s1['cost_per_1k_turns_inr']} | ₹{s2['cost_per_1k_turns_inr']} |")
    print(f"\nDetailed logs saved to {RESULTS_PATH}")


if __name__ == "__main__":
    main()