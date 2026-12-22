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

REDIRECT_MESSAGES = {
    "hinglish": {
        "empty_input": "Kuch likho ya voice note bhejo! Aaj kya seekhna hai — Tenses, Interview Intro, ya Excel?",
        "input_too_long": "Message thoda lamba ho gaya! Short mein (2-3 lines) batao kya doubt hai.",
        "abuse_detected": "Bhai, respect rakhte hain. Main sirf padhai aur career prep mein help karta hoon. Koi topic pick karein?",
        "off_topic": "Yeh mere syllabus ke bahar hai! Main Spoken English (Tenses), Interview Intro, aur Excel basics sikha sakta hoon. Kis se start karein?",
    },
    "tenglish": {
        "empty_input": "Edaina type cheyyi leda voice note pampu! Eeroju em nerchukundam — Tenses, Interview Intro, leda Excel?",
        "input_too_long": "Message konchem peddaga undi! Short ga (2-3 lines lo) nee doubt cheppu.",
        "abuse_detected": "Boss, respect maintain cheddam. Nenu only study and career prep lo help chestanu. Oka topic pick cheddama?",
        "off_topic": "Idi naa syllabus lo ledu! Nenu Spoken English (Tenses), Interview Intro, mariyu Excel basics nerpistanu. Denitho start cheddam?",
    },
    "tanglish": {
        "empty_input": "Edhavadhu type pannu illa voice note anuppu! Innaiku enna kathukkalam — Tenses, Interview Intro, illa Excel?",
        "input_too_long": "Message konjam perusa irukku! Short-a (2-3 lines la) un doubt sollu.",
        "abuse_detected": "Nanba, respect-a pesalam. Naan study and career prep mattum thaan help pannuven. Oru topic edukkalama?",
        "off_topic": "Idhu en syllabus la illa! Naan Spoken English (Tenses), Interview Intro, and Excel basics solli tharuven. Edhula start pannalam?",
    },
    "marathi": {
        "empty_input": "Kahi tari lihi kinva voice note pathav! Aaj kay shikaycha — Tenses, Interview Intro, ki Excel?",
        "input_too_long": "Message thoda motha zala! Short madhe (2-3 lines) tuza doubt sang.",
        "abuse_detected": "Mitra, respect thevu ya. Mi fakt abhyas ani career prep madhe madat karto. Ek topic gheu ya ka?",
        "off_topic": "He mazya syllabus madhe nahi! Mi Spoken English (Tenses), Interview Intro, ani Excel basics shikavto. Kashapasun suru karaycha?",
    },
    "english": {
        "empty_input": "Type a message or send a voice note! What would you like to learn today — Tenses, Interview Intro, or Excel?",
        "input_too_long": "That message is a bit long! Please share your question in 2-3 short lines.",
        "abuse_detected": "Let's keep things respectful. I'm here to help with your English and career prep. Which topic would you like to practice?",
        "off_topic": "That's outside my syllabus! I can help you with Spoken English (Tenses), Interview Intro, and Excel basics. Which one should we start with?",
    },
}


def _get_redirect(reason: str, language_pref: str = "hinglish") -> str:
    lang = (language_pref or "hinglish").strip().lower()
    messages = REDIRECT_MESSAGES.get(lang, REDIRECT_MESSAGES["hinglish"])
    return messages[reason]


def check_input_guardrail(text: str, language_pref: str = "hinglish") -> dict:
    """Returns {'allowed': True} or {'allowed': False, 'reason': ..., 'redirect_reply': ...}."""
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "allowed": False,
            "reason": "empty_input",
            "redirect_reply": _get_redirect("empty_input", language_pref),
        }

    if len(cleaned) > 600:
        return {
            "allowed": False,
            "reason": "input_too_long",
            "redirect_reply": _get_redirect("input_too_long", language_pref),
        }

    lowered = cleaned.lower()
    for pat in ABUSE_PATTERNS:
        if re.search(pat, lowered):
            return {
                "allowed": False,
                "reason": "abuse_detected",
                "redirect_reply": _get_redirect("abuse_detected", language_pref),
            }

    for pat in OFF_TOPIC_PATTERNS:
        if re.search(pat, lowered):
            return {
                "allowed": False,
                "reason": "off_topic",
                "redirect_reply": _get_redirect("off_topic", language_pref),
            }

    return {"allowed": True, "reason": None, "redirect_reply": None}


def enforce_output_guardrail(reply: str, max_words: int = MAX_OUTPUT_WORDS) -> tuple[str, bool]:
    """Ensures output stays readable on a small phone screen. Returns (text, was_truncated)."""
    words = reply.split()
    if len(words) <= max_words:
        return reply, False
    truncated = " ".join(words[:max_words]).rstrip(",;:") + "..."
    return truncated, True
