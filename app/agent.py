import os
import re
import time
from dotenv import load_dotenv
from google import genai
from google.genai import types

from app import tools as tool_impl
from app.db import (
    MAX_SKILL_LEVEL,
    get_agent_context,
    init_db,
    record_chat_turn,
)
from app.guardrails import MAX_OUTPUT_WORDS, check_input_guardrail
from app.pricing import compute_gemini_llm_cost_paise

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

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
        "   - Call adjust_difficulty after evaluating a quiz or clear mastery/struggle.\n"
        "4. MEMORY: Reference the user's unresolved mistakes naturally if relevant.\n"
        "5. END WITH 1 ACTION: Always end with one tiny question or practice prompt so the user replies."
    ),
    "v3_optimized": (
        "You are BhashaCoach, a sharp, friendly micro-tutor for Indian learners on budget phones.\n"
        "MANDATORY TOOL RULES (NEVER SKIP):\n"
        "1. CURRICULUM: If the user asks to learn tenses, interview intro, or Excel, you MUST call `fetch_micro_lesson(topic, level)` FIRST. Never teach from memory alone.\n"
        "2. MISTAKES: If the user's message contains ANY English grammar, tense, or phrasing error (e.g., 'Myself Rohit', 'I am going daily', 'have submitted yesterday'), you MUST call `log_user_mistake(concept, example_error)` BEFORE replying.\n"
        "3. QUIZ: Call `generate_3q_quiz(topic, level)` ONLY when the user explicitly asks for a quiz/test. NEVER call it if they are confused.\n"
        "4. QUIZ GRADING: When the user replies with answers to a quiz, ALWAYS call `submit_quiz_answers(answer_1, answer_2, answer_3)` so the server grades it deterministically.\n"
        "5. LEVEL UP/DOWN: NEVER claim a user leveled up unless a tool response explicitly returns `leveled_up: true` or `changed: true`. If a user claims a quiz score without having taken a quiz, do NOT call `adjust_difficulty('up', ...)` blindly—offer to run a quick 3-question quiz to verify and unlock the next level. Call `adjust_difficulty('down', reason)` only if the user is struggling.\n"
        "STYLE RULES:\n"
        "- CONCISE: 3-4 short lines (~55-90 words). No walls of text.\n"
        "- NATURAL TONE: Talk like a helpful senior from Indore/Hyderabad/Vizag/Chennai/Pune in the active language mode.\n"
        "- END WITH 1 ACTION: Always end with one short practice prompt or question."
    ),
}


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
        f"Level: {p['skill_level']}/{MAX_SKILL_LEVEL} | XP: {p.get('xp', 0)} | Streak: {p['streak_days']}d | "
        f"Past mistakes: {mistake_str}"
    )


def _safety_trim_runaway(text: str, max_words: int = MAX_OUTPUT_WORDS) -> str:
    """Non-destructive sentence-boundary trim ONLY if a runaway output exceeds 220 words."""
    words = text.split()
    if len(words) <= max_words:
        return text

    # Find character position around max_words while preserving newlines
    count = 0
    cut_idx = len(text)
    for match in re.finditer(r"\S+", text):
        count += 1
        if count == max_words:
            cut_idx = match.end()
            break

    candidate = text[:cut_idx]
    last_end = max(candidate.rfind("."), candidate.rfind("!"), candidate.rfind("?"))
    if last_end > len(candidate) // 2:
        return candidate[: last_end + 1].strip()
    return candidate.rstrip(",;:") + "..."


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
    if not guard.allowed:
        safe_reply = guard.safe_reply or ""
        return {
            "reply": safe_reply,
            "tools_called": [],
            "guardrail_triggered": guard.reason,
            "guardrail_category": guard.category,
            "latency_ms": int((time.perf_counter() - start) * 1000),
            "cost_paise": 0.0,
            "word_count": len(safe_reply.split()),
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
    quiz_xp_awarded = 0

    # Wrap tools that need user_id/session_id (NO default parameter values allowed by Gemini SDK)
    def fetch_micro_lesson(topic: str, level: int) -> dict:
        """Fetch a micro-lesson. topic must be one of: tenses, interview_intro, excel_basics. level is 1, 2, or 3."""
        return tool_impl.fetch_micro_lesson(topic=topic, level=level)

    def generate_3q_quiz(topic: str, level: int) -> dict:
        """Generate a 3-question quiz for topic ('tenses', 'interview_intro', 'excel_basics') and level (1, 2, or 3)."""
        return tool_impl.generate_3q_quiz(user_id=user_id, topic=topic, level=level, session_id=session_id)

    def submit_quiz_answers(answer_1: str, answer_2: str, answer_3: str) -> dict:
        """Grade the user's 3 answers to their active quiz deterministically on the server."""
        nonlocal leveled_up, current_skill_level, quiz_xp_awarded
        res = tool_impl.submit_quiz_answers(
            user_id=user_id,
            answer_1=answer_1,
            answer_2=answer_2,
            answer_3=answer_3,
            session_id=session_id,
        )
        if res.get("graded"):
            quiz_xp_awarded += int(res.get("xp_awarded") or 0)
            if res.get("leveled_up"):
                leveled_up = True
            if res.get("new_level"):
                current_skill_level = int(res["new_level"])
        return res

    def log_user_mistake(concept: str, example_error: str) -> dict:
        """Log a user's mistake to persistent memory for future review."""
        return tool_impl.log_user_mistake(user_id=user_id, concept=concept, example_error=example_error)

    def adjust_difficulty(direction: str, reason: str) -> dict:
        """Adjust user difficulty level ('up' or 'down') with a brief reason. 'up' requires a verified passing quiz."""
        nonlocal leveled_up, current_skill_level
        res = tool_impl.adjust_difficulty(user_id=user_id, direction=direction, reason=reason)
        if res.get("leveled_up"):
            leveled_up = True
        if res.get("new_level"):
            current_skill_level = int(res["new_level"])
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
        tools=[fetch_micro_lesson, generate_3q_quiz, submit_quiz_answers, log_user_mistake, adjust_difficulty],
        temperature=0.3,
        max_output_tokens=280,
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
    thoughts_tok = getattr(usage, "thoughts_token_count", 0) or 0
    cost_paise = compute_gemini_llm_cost_paise(in_tok, out_tok, thoughts_tok)

    # Extract tool names called (if any) from automatic function calling history
    tools_called = []
    if getattr(response, "automatic_function_calling_history", None):
        for item in response.automatic_function_calling_history:
            for part in getattr(item, "parts", []) or []:
                if getattr(part, "function_call", None):
                    tools_called.append(part.function_call.name)

    reply_text = _safety_trim_runaway((response.text or "").strip())

    # Award +10 XP for completed turn (+15 bonus if leveled up; quiz_xp_awarded already persisted by submit_quiz_answers)
    turn_xp = 10 + (15 if leveled_up else 0)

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
        xp_earned=turn_xp,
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
        "guardrail_triggered": None,
        "guardrail_category": None,
        "xp_earned": turn_xp + quiz_xp_awarded,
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
