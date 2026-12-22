import os
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types
from app.guardrails import check_input_guardrail, enforce_output_guardrail
from app.db import (
    get_agent_context,
    init_db,
    record_chat_turn,
)
from app import tools as tool_impl

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

# Approximate pricing in INR paise per 1M tokens (Gemini 2.5 Flash: ~$0.15 in / $0.60 out @ ₹85/USD)
# 1 USD = 8500 paise -> $0.15 = 1275 paise/1M tokens; $0.60 = 5100 paise/1M tokens
INPUT_PAISE_PER_1M = 1275.0
OUTPUT_PAISE_PER_1M = 5100.0

LANGUAGE_STYLES = {
    "hinglish": (
        "LANGUAGE MODE: HINGLISH. Speak in casual, natural Hindi + simple English in Latin script "
        "(e.g., 'Dekho, simple rule hai...'). NEVER use Devanagari or robotic textbook Hindi."
    ),
    "tenglish": (
        "LANGUAGE MODE: TENGLISH. Speak in casual, natural Telugu + simple English in Latin script "
        "(e.g., 'Choodu, simple rule enti ante...'). NEVER use Telugu script; write Telugu words naturally in English letters."
    ),
    "tanglish": (
        "LANGUAGE MODE: TANGLISH. Speak in casual, natural Tamil + simple English in Latin script "
        "(e.g., 'Paaru, simple rule enna na...'). NEVER use Tamil script; write Tamil words naturally in English letters."
    ),
    "marathi": (
        "LANGUAGE MODE: MARATHI (Romanized). Speak in casual, natural Marathi + simple English in Latin script "
        "(e.g., 'Bagh, simple rule ahe...'). NEVER use Devanagari script; write Marathi words naturally in English letters."
    ),
    "english": (
        "LANGUAGE MODE: INDIAN ENGLISH. Speak in warm, simple, everyday Indian English. "
        "Keep sentences short, encouraging, and easy to understand for a beginner."
    ),
}

PROMPTS = {
    "v1_baseline": (
        "You are BhashaCoach, a helpful Hinglish tutor for Indian learners. "
        "Help the user learn spoken English, interview prep, and Excel basics. "
        "Keep answers short and friendly."
    ),
    "v2_structured": (
        "You are BhashaCoach, a sharp, friendly Hinglish micro-tutor for Indian learners on budget phones.\n"
        "RULES:\n"
        "1. STRICT LENGTH: Maximum 65 words per reply. No walls of text.\n"
        "2. NATURAL HINGLISH: Speak like a supportive senior from Indore/Hyderabad—casual Hindi + simple English "
        "(e.g., 'Dekho, simple rule hai...'). NEVER use robotic textbook Hindi.\n"
        "3. TOOL DISCIPLINE:\n"
        "   - Call fetch_micro_lesson when the user wants to learn a topic (tenses, interview_intro, excel_basics).\n"
        "   - Call generate_3q_quiz ONLY when the user says they are ready for a quiz/test, NOT when confused.\n"
        "   - Call log_user_mistake whenever the user makes a grammar/concept error.\n"
        "   - Call adjust_difficulty(+1 or -1) after evaluating a quiz or clear mastery/struggle.\n"
        "4. MEMORY: Reference the user's unresolved mistakes naturally if relevant.\n"
        "5. END WITH 1 ACTION: Always end with one tiny question or practice prompt so the user replies."
    ),
    "v3_optimized": (
        "You are BhashaCoach, a sharp, friendly micro-tutor for Indian learners on budget phones.\n"
        "MANDATORY TOOL RULES (NEVER SKIP):\n"
        "1. CURRICULUM: If the user asks to learn tenses, interview intro, or Excel, you MUST call `fetch_micro_lesson` FIRST. Never teach from memory alone.\n"
        "2. MISTAKES: If the user's message contains ANY English grammar, tense, or phrasing error (e.g., 'Myself Rohit', 'I am going daily', 'have submitted yesterday'), you MUST call `log_user_mistake` BEFORE replying.\n"
        "3. LEVEL UP/DOWN: If the user says they aced a quiz, wants the next level, or is struggling, you MUST call `adjust_difficulty` (+1 or -1). Never claim you changed their level without calling the tool.\n"
        "4. QUIZ: Call `generate_3q_quiz` ONLY when the user explicitly asks for a quiz/test. NEVER call it if they are confused.\n"
        "STYLE RULES:\n"
        "- STRICT LENGTH: Max 65 words. No walls of text.\n"
        "- NATURAL TONE: Talk like a helpful senior from Indore/Hyderabad/Vizag/Chennai/Pune in the active language mode.\n"
        "- END WITH 1 ACTION: Always end with one short practice prompt or question."
    ),
}


def estimate_cost_paise(input_tokens: int, output_tokens: int) -> float:
    in_cost = (input_tokens / 1_000_000) * INPUT_PAISE_PER_1M
    out_cost = (output_tokens / 1_000_000) * OUTPUT_PAISE_PER_1M
    return round(in_cost + out_cost, 4)


def build_context_block(memory: dict) -> str:
    p = memory["profile"]
    mistakes = memory["unresolved_mistakes"]
    mistake_str = (
        "; ".join(f"{m['concept']} (e.g., '{m['example_error']}')" for m in mistakes)
        if mistakes
        else "None yet"
    )
    return (
        f"[USER MEMORY] Name: {p['name']} | Pref: {p['language_pref']} | Goal: {p.get('goal', 'interview_intro')} | "
        f"Level: {p['skill_level']}/5 | XP: {p.get('xp', 0)} | Streak: {p['streak_days']}d | "
        f"Past mistakes: {mistake_str}"
    )


def run_turn(
    user_id: str,
    user_message: str,
    prompt_version: str = "v3_optimized",
    model_name: str = "gemini-3.5-flash-lite",
    session_id: str | None = None,
    topic: str | None = None,
    language_pref: str | None = None,
) -> dict:
    start = time.perf_counter()
    db_t0 = time.perf_counter()
    memory = get_agent_context(user_id, session_id=session_id, recent_turns=6)
    db_ms = int((time.perf_counter() - db_t0) * 1000)
    user_profile = memory["profile"]
    lang_pref = (language_pref or user_profile.get("language_pref") or "hinglish").strip().lower()

    guard = check_input_guardrail(user_message, language_pref=lang_pref)
    if not guard["allowed"]:
        return {
            "reply": guard["redirect_reply"],
            "tools_called": [],
            "guardrail_triggered": guard["reason"],
            "latency_ms": int((time.perf_counter() - start) * 1000),
            "cost_paise": 0.0,
            "word_count": len(guard["redirect_reply"].split()),
            "xp_earned": 0,
            "new_xp": user_profile.get("xp", 0),
            "skill_level": user_profile.get("skill_level", 1),
            "language_pref": lang_pref,
            "mistake_logged": False,
            "session_id": session_id,
            "session_title": memory.get("session_title"),
            "profile_delta": {
                "xp": user_profile.get("xp", 0),
                "skill_level": user_profile.get("skill_level", 1),
                "streak_days": user_profile.get("streak_days", 1),
                "total_cost_paise": user_profile.get("total_cost_paise", 0.0),
            },
            "db_ms": db_ms,
            "llm_ms": 0,
        }

    leveled_up = False
    current_skill_level = user_profile["skill_level"]

    # Wrap tools that need user_id so the LLM doesn't have to guess user_id
    # IMPORTANT: Do not put default parameter values in these wrapped tool signatures.
    def fetch_micro_lesson(topic: str, level: int) -> dict:
        """Fetch a micro-lesson. topic must be one of: tenses, interview_intro, excel_basics. level is 1 or 2."""
        return tool_impl.fetch_micro_lesson(topic=topic, level=level)

    def generate_3q_quiz(topic: str) -> dict:
        """Generate a 3-question quiz. topic must be one of: tenses, interview_intro, excel_basics."""
        return tool_impl.generate_3q_quiz(topic=topic)

    def log_user_mistake(concept: str, example_error: str) -> dict:
        """Log a user's mistake to persistent memory for future review."""
        return tool_impl.log_user_mistake(user_id=user_id, concept=concept, example_error=example_error)

    def adjust_difficulty(delta: int) -> dict:
        """Adjust user difficulty level by +1 (harder) or -1 (easier)."""
        nonlocal leveled_up, current_skill_level
        res = tool_impl.adjust_difficulty(user_id=user_id, delta=delta)
        if res.get("new_level", 1) > res.get("old_level", 1):
            leveled_up = True
        current_skill_level = res.get("new_level", current_skill_level)
        return res

    # Build conversation history
    contents = []
    for msg in memory["recent_history"]:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_message)]))

    lang_instruction = LANGUAGE_STYLES.get(lang_pref, LANGUAGE_STYLES["hinglish"])
    base_prompt = PROMPTS.get(prompt_version, PROMPTS["v3_optimized"])
    system_instruction = f"{base_prompt}\n\n{lang_instruction}\n\n{build_context_block(memory)}"

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=[fetch_micro_lesson, generate_3q_quiz, log_user_mistake, adjust_difficulty],
        temperature=0.3,
        thinking_config={"thinking_level": "minimal"},
    )

    llm_t0 = time.perf_counter()
    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=config,
    )
    llm_ms = int((time.perf_counter() - llm_t0) * 1000)

    latency_ms = int((time.perf_counter() - start) * 1000)
    usage = response.usage_metadata
    in_tok = getattr(usage, "prompt_token_count", 0) or 0
    out_tok = getattr(usage, "candidates_token_count", 0) or 0
    cost_paise = estimate_cost_paise(in_tok, out_tok)

    # Extract tool names called (if any) from automatic function calling history
    tools_called = []
    if getattr(response, "automatic_function_calling_history", None):
        for item in response.automatic_function_calling_history:
            for part in getattr(item, "parts", []) or []:
                if getattr(part, "function_call", None):
                    tools_called.append(part.function_call.name)

    reply_text = (response.text or "").strip()
    reply_text, was_truncated = enforce_output_guardrail(reply_text)

    # Award +10 XP for completed turn, +15 bonus XP if leveled up
    xp_earned = 10 + (15 if leveled_up else 0)

    new_title = None
    if session_id and len(memory["recent_history"]) == 0 and memory.get("session_title") == "New Chat":
        cleaned_snippet = " ".join((user_message or "").strip().split())
        if cleaned_snippet:
            new_title = (cleaned_snippet[:33] + "...") if len(cleaned_snippet) > 36 else cleaned_snippet

    db_t1 = time.perf_counter()
    profile_delta = record_chat_turn(
        user_id=user_id,
        session_id=session_id,
        user_message=user_message,
        reply_text=reply_text,
        tools_called=tools_called,
        latency_ms=latency_ms,
        cost_paise=cost_paise,
        xp_earned=xp_earned,
        new_session_title=new_title,
    )
    db_ms += int((time.perf_counter() - db_t1) * 1000)
    total_ms = int((time.perf_counter() - start) * 1000)

    return {
        "reply": reply_text,
        "tools_called": tools_called,
        "latency_ms": total_ms,
        "cost_paise": cost_paise,
        "word_count": len(reply_text.split()),
        "guardrail_triggered": "output_truncated" if was_truncated else None,
        "xp_earned": xp_earned,
        "new_xp": profile_delta["xp"],
        "skill_level": current_skill_level,
        "language_pref": lang_pref,
        "mistake_logged": "log_user_mistake" in tools_called,
        "session_id": session_id,
        "session_title": new_title or memory.get("session_title"),
        "profile_delta": profile_delta,
        "db_ms": db_ms,
        "llm_ms": llm_ms,
    }


if __name__ == "__main__":
    init_db()
    res = run_turn("demo_user", "sir mujhe tense smjh nhi aa rha, kal intrvw h")
    print(res)
