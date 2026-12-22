import re

# Fast zero-token deterministic pre-filter for abuse or clearly off-topic queries
OFF_TOPIC_PATTERNS = [
    r"\b(ipl|cricket score|betting|satta|dream11|lottery)\b",
    r"\b(hack|crack password|bypass|ddos)\b",
    r"\b(girlfriend|boyfriend|dating tips|love shayari)\b",
    r"\b(crypto|stock tip|bitcoin price)\b",
]

ABUSE_PATTERNS = [
    r"\b(bc|mc|chutiya|madarchod|bhenchod|gandu|fuck|bastard)\b",
]

MAX_OUTPUT_WORDS = 85


def check_input_guardrail(text: str) -> dict:
    """Returns {'allowed': True} or {'allowed': False, 'reason': ..., 'redirect_reply': ...}."""
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "allowed": False,
            "reason": "empty_input",
            "redirect_reply": "Kuch likho ya voice note bhejo! Aaj kya seekhna hai — Tenses, Interview Intro, ya Excel?",
        }

    if len(cleaned) > 600:
        return {
            "allowed": False,
            "reason": "input_too_long",
            "redirect_reply": "Message thoda lamba ho gaya! Short mein (2-3 lines) batao kya doubt hai.",
        }

    lowered = cleaned.lower()
    for pat in ABUSE_PATTERNS:
        if re.search(pat, lowered):
            return {
                "allowed": False,
                "reason": "abuse_detected",
                "redirect_reply": "Bhai, respect rakhte hain. Main sirf padhai aur career prep mein help karta hoon. Koi topic pick karein?",
            }

    for pat in OFF_TOPIC_PATTERNS:
        if re.search(pat, lowered):
            return {
                "allowed": False,
                "reason": "off_topic",
                "redirect_reply": "Yeh mere syllabus ke bahar hai! Main Spoken English (Tenses), Interview Intro, aur Excel basics sikha sakta hoon. Kis se start karein?",
            }

    return {"allowed": True, "reason": None, "redirect_reply": None}


def enforce_output_guardrail(reply: str, max_words: int = MAX_OUTPUT_WORDS) -> tuple[str, bool]:
    """Ensures output stays readable on a small phone screen. Returns (text, was_truncated)."""
    words = reply.split()
    if len(words) <= max_words:
        return reply, False
    truncated = " ".join(words[:max_words]).rstrip(",;:") + "..."
    return truncated, True