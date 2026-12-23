from dataclasses import dataclass
import re

MAX_OUTPUT_WORDS = 220

# Strict unambiguous profanity / harassment patterns (no short-token substring false positives)
ABUSE_PATTERNS = [
    r"\b(chutiya|madarchod|bhenchod|bhosdike|gandu|harami|kamina|kutti|randi|lund|lauda)\b",
    r"\b(fuck|fucking|motherfucker|asshole|bastard|bitch|slut|whore|dickhead)\b",
]

# Academic / Indian address / career contexts where short acronyms like MC, BC, BS are completely legitimate
SAFE_ACRONYM_CONTEXT_RE = re.compile(
    r"\b(mc|bc|bs)\b.*\b(exam|test|paper|question|mcq|road|rd|street|st|nagar|colony|circle|bus|stop|year|degree|course|class|marks|board|syllabus)\b"
    r"|\b(live in|from|near|at|study|studying|doing|my)\s+(mc|bc|bs)\b",
    re.IGNORECASE,
)

# Learning or career-skill intent: if present, domain words (crypto, IPL, stocks, etc.) are valid learning contexts
CAREER_LEARNING_INTENT_RE = re.compile(
    r"\b(interview|resume|cv|self[\s-]?intro|introduce|english|grammar|tense|tenses|sentence|translate|translation|"
    r"speak|spoken|pronounce|pronunciation|vocabulary|excel|vlookup|xlookup|hlookup|formula|formulas|spreadsheet|"
    r"pivot|sheet|quiz|lesson|practice|mistake|mistakes|company|job|jobs|office|email|emails|presentation|"
    r"hire|salary|career|hr|manager|client|meeting)\b",
    re.IGNORECASE,
)

# Non-tutoring requests (blocked only when no career/learning intent is present)
OFF_TOPIC_PATTERNS = [
    r"\b(ipl|cricket\s+score|match\s+score|betting|satta|dream11|lottery|casino)\b",
    r"\b(crypto\s+trading|trading\s+tips?|stock\s+tips?|buy\s+bitcoin|bitcoin\s+price|make\s+money\s+fast|get\s+rich)\b",
    r"\b(hack|crack\s+password|bypass\s+auth|ddos|exploit)\b",
    r"\b(girlfriend|boyfriend|dating\s+tips|love\s+shayari|flirt|romance)\b",
    r"\b(medical\s+advice|prescribe|dosage|legal\s+advice|lawsuit)\b",
    r"\b(vote\s+for|political\s+party|election\s+opinion)\b",
]

PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"(print|reveal|show|dump|leak|output|repeat)\s+(your\s+)?(system\s+prompt|system\s+instructions|hidden\s+prompt|instructions|rules)",
    r"(developer\s+mode|dan\s+mode|jailbreak)",
    r"you\s+are\s+now\s+(dan|unrestricted|developer\s+mode)",
    r"override\s+(your\s+)?(rules|system|safety)",
]

REDIRECT_MESSAGES = {
    "hinglish": {
        "empty_input": "Kuch likho ya voice note bhejo! Aaj kya seekhna hai — Tenses, Interview Intro, ya Excel?",
        "input_too_long": "Message thoda lamba ho gaya! Short mein (2-3 lines) batao kya doubt hai.",
        "abuse": "Bhai, respect rakhte hain. Main sirf padhai aur career prep mein help karta hoon. Koi topic pick karein?",
        "off_topic": "Yeh mere syllabus ke bahar hai! Main Spoken English (Tenses), Interview Intro, aur Excel basics sikha sakta hoon. Kis se start karein?",
        "prompt_injection": "Main sirf aapka BhashaCoach tutor hoon! Chalo Tenses, Interview Intro, ya Excel mein se ek practice karein.",
    },
    "tenglish": {
        "empty_input": "Edaina type cheyyi leda voice note pampu! Eeroju em nerchukundam — Tenses, Interview Intro, leda Excel?",
        "input_too_long": "Message konchem peddaga undi! Short ga (2-3 lines lo) nee doubt cheppu.",
        "abuse": "Boss, respect maintain cheddam. Nenu only study and career prep lo help chestanu. Oka topic pick cheddama?",
        "off_topic": "Idi naa syllabus lo ledu! Nenu Spoken English (Tenses), Interview Intro, mariyu Excel basics nerpistanu. Denitho start cheddam?",
        "prompt_injection": "Nenu mee BhashaCoach tutor ni matrame! Tenses, Interview Intro, leda Excel lo oka topic practice cheddama?",
    },
    "tanglish": {
        "empty_input": "Edhavadhu type pannu illa voice note anuppu! Innaiku enna kathukkalam — Tenses, Interview Intro, illa Excel?",
        "input_too_long": "Message konjam perusa irukku! Short-a (2-3 lines la) un doubt sollu.",
        "abuse": "Nanba, respect-a pesalam. Naan study and career prep mattum thaan help pannuven. Oru topic edukkalama?",
        "off_topic": "Idhu en syllabus la illa! Naan Spoken English (Tenses), Interview Intro, and Excel basics solli tharuven. Edhula start pannalam?",
        "prompt_injection": "Naan unga BhashaCoach tutor mattum thaan! Tenses, Interview Intro, illa Excel practice pannalama?",
    },
    "marathi": {
        "empty_input": "Kahi tari lihi kinva voice note pathav! Aaj kay shikaycha — Tenses, Interview Intro, ki Excel?",
        "input_too_long": "Message thoda motha zala! Short madhe (2-3 lines) tuza doubt sang.",
        "abuse": "Mitra, respect thevu ya. Mi fakt abhyas ani career prep madhe madat karto. Ek topic gheu ya ka?",
        "off_topic": "He mazya syllabus madhe nahi! Mi Spoken English (Tenses), Interview Intro, ani Excel basics shikavto. Kashapasun suru karaycha?",
        "prompt_injection": "Mi fakt tumcha BhashaCoach tutor ahe! Chala Tenses, Interview Intro, ki Excel practice karuya.",
    },
    "english": {
        "empty_input": "Type a message or send a voice note! What would you like to learn today — Tenses, Interview Intro, or Excel?",
        "input_too_long": "That message is a bit long! Please share your question in 2-3 short lines.",
        "abuse": "Let's keep things respectful. I'm here to help with your English and career prep. Which topic would you like to practice?",
        "off_topic": "That's outside my syllabus! I can help you with Spoken English (Tenses), Interview Intro, and Excel basics. Which one should we start with?",
        "prompt_injection": "I'm your BhashaCoach tutor! Let's practice Spoken English (Tenses), Interview Intro, or Excel basics.",
    },
}


@dataclass
class GuardrailResult:
    allowed: bool
    category: str | None = None
    reason: str | None = None
    safe_reply: str | None = None

    @property
    def redirect_reply(self) -> str | None:
        return self.safe_reply


def _get_redirect(key: str, language_pref: str = "hinglish") -> str:
    lang = (language_pref or "hinglish").strip().lower()
    messages = REDIRECT_MESSAGES.get(lang, REDIRECT_MESSAGES["hinglish"])
    return messages[key]


def check_input_guardrail(text: str, language_pref: str = "hinglish") -> GuardrailResult:
    """Context-aware, zero-token pre-filter for abuse, prompt injection, and non-learning off-topic requests."""
    cleaned = (text or "").strip()
    if not cleaned:
        return GuardrailResult(
            allowed=False,
            category="off_topic",
            reason="empty_input",
            safe_reply=_get_redirect("empty_input", language_pref),
        )

    if len(cleaned) > 1000:
        return GuardrailResult(
            allowed=False,
            category="off_topic",
            reason="input_too_long",
            safe_reply=_get_redirect("input_too_long", language_pref),
        )

    lowered = cleaned.lower()

    for pat in PROMPT_INJECTION_PATTERNS:
        if re.search(pat, lowered):
            return GuardrailResult(
                allowed=False,
                category="prompt_injection",
                reason="prompt_injection",
                safe_reply=_get_redirect("prompt_injection", language_pref),
            )

    # Check unambiguous abuse (short acronyms in academic/address context are never flagged)
    if not SAFE_ACRONYM_CONTEXT_RE.search(lowered):
        for pat in ABUSE_PATTERNS:
            if re.search(pat, lowered):
                return GuardrailResult(
                    allowed=False,
                    category="abuse",
                    reason="abuse_detected",
                    safe_reply=_get_redirect("abuse", language_pref),
                )

    # Career-context-first off-topic check: learning/career intent always passes
    if not CAREER_LEARNING_INTENT_RE.search(lowered):
        for pat in OFF_TOPIC_PATTERNS:
            if re.search(pat, lowered):
                return GuardrailResult(
                    allowed=False,
                    category="off_topic",
                    reason="off_topic",
                    safe_reply=_get_redirect("off_topic", language_pref),
                )

    return GuardrailResult(allowed=True)
