import asyncio
import base64
import concurrent.futures
import io
import logging
import os
import re
import threading
import time
import wave
from collections import OrderedDict

import edge_tts
import httpx
from google import genai
from google.genai import types

from app.agent import client

logger = logging.getLogger(__name__)

# Dedicated v1beta client required for Gemini TTS (18s timeout in ms)
tts_client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options={"api_version": "v1beta", "timeout": 18000},
)

SARVAM_LANG_MAP = {
    "hinglish": "hi-IN",
    "tenglish": "te-IN",
    "tanglish": "ta-IN",
    "marathi": "mr-IN",
    "english": "en-IN",
}

GEMINI_STYLES = {
    "hinglish": (
        "Warm, friendly young Indian mentor speaking natural conversational Hinglish "
        "with an authentic North Indian accent, relaxed everyday cadence, and encouraging tone."
    ),
    "tenglish": (
        "Warm, friendly young Indian mentor from Hyderabad speaking natural conversational Tenglish "
        "with an authentic Telugu-English accent and encouraging tone."
    ),
    "tanglish": (
        "Warm, friendly young Indian mentor from Chennai speaking natural conversational Tanglish "
        "with an authentic Tamil-English accent and encouraging tone."
    ),
    "marathi": (
        "Warm, friendly young Indian mentor from Pune speaking natural conversational Marathi-English "
        "with an authentic Marathi accent and encouraging tone."
    ),
    "english": (
        "Warm, friendly young Indian mentor speaking natural everyday Indian English "
        "with clear, encouraging conversational pacing."
    ),
}

GEMINI_VOICES = {
    "female": "Aoede",
    "male": "Puck",
}

VOICE_MAP = {
    "hinglish": {"female": "hi-IN-SwaraNeural", "male": "hi-IN-MadhurNeural"},
    "tenglish": {"female": "te-IN-ShrutiNeural", "male": "te-IN-MohanNeural"},
    "tanglish": {"female": "ta-IN-PallaviNeural", "male": "ta-IN-ValluvarNeural"},
    "marathi": {"female": "mr-IN-AarohiNeural", "male": "mr-IN-ManoharNeural"},
    "english": {
        "female": "en-IN-NeerjaExpressiveNeural",
        "female_fallback": "en-IN-NeerjaNeural",
        "male": "en-IN-PrabhatNeural",
    },
}

NATIVE_SCRIPT_TARGETS = {
    "hinglish": ("Hindi", "Devanagari script", "'Dekho, simple rule hai' -> 'देखो, simple rule है'"),
    "tenglish": ("Telugu", "Telugu script", "'Choodu, simple rule enti ante' -> 'చూడు, simple rule ఏంటి అంటే'"),
    "tanglish": ("Tamil", "Tamil script", "'Rule namma padikkalam: Daily panra habits-ku' -> 'Rule நம்ம படிக்கலாம்: Daily பண்ற habits-கு'"),
    "marathi": ("Marathi", "Devanagari script", "'Bagh, simple rule ahe' -> 'बघ, simple rule आहे'"),
}

_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u27BF"
    "]+",
    flags=re.UNICODE,
)

# 128-entry in-memory LRU cache: key -> (audio_bytes, media_type, engine_name, fallback_reason)
_TTS_CACHE_MAX = 128
_tts_cache: OrderedDict[tuple[str, str, str, str], tuple[bytes, str, str, str | None]] = OrderedDict()
_cache_lock = asyncio.Lock()

# 256-entry in-memory LRU cache for native-script normalization
_NORM_CACHE_MAX = 256
_norm_cache: OrderedDict[tuple[str, str], str] = OrderedDict()
_norm_lock = threading.Lock()
_NATIVE_SCRIPT_RE = re.compile(r"[\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F]")

_sarvam_http_client: httpx.AsyncClient | None = None


def _get_sarvam_client() -> httpx.AsyncClient:
    global _sarvam_http_client
    if _sarvam_http_client is None or _sarvam_http_client.is_closed:
        _sarvam_http_client = httpx.AsyncClient(timeout=10.0)
    return _sarvam_http_client


async def close_tts_client() -> None:
    global _sarvam_http_client
    if _sarvam_http_client is not None and not _sarvam_http_client.is_closed:
        await _sarvam_http_client.aclose()
    _sarvam_http_client = None


def _clean_text_for_speech(text: str) -> str:
    cleaned = _URL_RE.sub("", text or "")
    cleaned = _EMOJI_RE.sub("", cleaned)
    cleaned = re.sub(r"[*_`#>~]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _format_rate(speed: float) -> str:
    clamped = max(0.75, min(1.5, float(speed or 1.0)))
    pct = int(round((clamped - 1.0) * 100))
    return f"{pct:+d}%"


def _normalize_with_gemini(cleaned_text: str, language_pref: str) -> str:
    lang_name, script_name, example = NATIVE_SCRIPT_TARGETS[language_pref]
    system_instruction = (
        f"You are a phonetic script normalizer for Indian Text-to-Speech.\n"
        f"Convert ONLY the {lang_name} words (written in Roman/Latin letters) into {script_name}.\n"
        f"Keep ALL English words, English example sentences, technical terms, and Excel formulas (like SUM, VLOOKUP) in English Latin script.\n"
        f"Example: {example}\n"
        f"Return ONLY the normalized spoken string with no quotes and no explanation."
    )
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=cleaned_text,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.0,
            max_output_tokens=200,
            thinking_config={"thinking_level": "minimal"},
        ),
    )
    normalized = (resp.text or "").strip().strip('"').strip("'")
    return normalized or cleaned_text


def prepare_speech_text(text: str, language_pref: str) -> str:
    """Cleans markdown/emojis and normalizes Romanized Indian words to native Unicode script."""
    cleaned = _clean_text_for_speech(text)
    if not cleaned:
        return ""

    lang = (language_pref or "hinglish").strip().lower()
    if lang == "english" or lang not in NATIVE_SCRIPT_TARGETS:
        return cleaned

    if _NATIVE_SCRIPT_RE.search(cleaned):
        return cleaned

    cache_key = (cleaned, lang)
    with _norm_lock:
        if cache_key in _norm_cache:
            _norm_cache.move_to_end(cache_key)
            return _norm_cache[cache_key]

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_normalize_with_gemini, cleaned, lang)
            normalized = future.result(timeout=10.0)
    except Exception as exc:
        logger.warning("prepare_speech_text fallback for %s (%s): %s", lang, type(exc).__name__, exc)
        normalized = cleaned

    with _norm_lock:
        _norm_cache[cache_key] = normalized
        _norm_cache.move_to_end(cache_key)
        if len(_norm_cache) > _NORM_CACHE_MAX:
            _norm_cache.popitem(last=False)
    return normalized


async def _sarvam_tts(spoken_text: str, lang: str, gender: str, speed: float) -> tuple[bytes, str]:
    sarvam_key = (os.getenv("SARVAM_API_KEY") or "").strip()
    if not sarvam_key:
        raise RuntimeError("SARVAM_API_KEY not configured")

    pace = max(0.7, min(1.4, float(speed or 1.0)))
    payload = {
        "text": spoken_text,
        "language_code": SARVAM_LANG_MAP.get(lang, "hi-IN"),
        "model": "bulbul:v3",
        "speaker": "priya" if gender == "female" else "shubh",
        "pace": pace,
        "output_audio_codec": "mp3",
    }
    headers = {
        "api-subscription-key": sarvam_key,
        "Content-Type": "application/json",
    }
    http = _get_sarvam_client()
    resp = await http.post("https://api.sarvam.ai/text-to-speech", headers=headers, json=payload)
    resp.raise_for_status()
    data = resp.json()

    audios = data.get("audios") or []
    if not audios:
        raise RuntimeError("Sarvam TTS returned empty audios list")
    mp3_bytes = base64.b64decode(audios[0])
    if not mp3_bytes:
        raise RuntimeError("Sarvam TTS decoded empty audio")
    return mp3_bytes, "audio/mpeg"


def _wrap_pcm_as_wav(pcm_bytes: bytes, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _format_fallback_reason(tier: str, exc: Exception) -> str:
    status = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    prefix = f"{tier}({status})" if status else f"{tier}({type(exc).__name__})"
    raw_msg = " ".join(str(exc or "").split())
    ascii_msg = raw_msg.encode("ascii", errors="ignore").decode("ascii")
    combined = f"{prefix}: {ascii_msg}" if ascii_msg else prefix
    return combined[:120]


def _is_transient_tts_error(exc: Exception) -> bool:
    msg = str(exc or "").lower()
    if "perday" in msg or "freetier" in msg:
        return False
    code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if code in (429, 503, 504):
        return True
    if code == 400:
        return False
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return True
    return any(tok in msg for tok in ("timeout", "timed out", "503", "429", "unavailable"))


def _gemini_tts_sync(spoken_text: str, lang: str, gender: str, speed: float) -> tuple[bytes, str]:
    style = GEMINI_STYLES.get(lang, GEMINI_STYLES["hinglish"])
    if speed <= 0.9:
        style += " Speaking slightly slowly and clearly."
    elif speed >= 1.15:
        style += " Speaking briskly and energetically."

    voice_name = GEMINI_VOICES.get(gender, "Aoede")
    part = types.Part(
        text=spoken_text,
        speech_metadata=types.SpeechMetadata(style=style),
    )
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
            )
        ),
    )

    resp = None
    for attempt in range(2):
        try:
            resp = tts_client.models.generate_content(
                model="gemini-3.8-flash-lite-tts",
                contents=[part],
                config=config,
            )
            break
        except Exception as exc:
            if attempt == 0 and _is_transient_tts_error(exc):
                logger.warning("Gemini TTS transient error (%s), retrying in 1.0s: %s", type(exc).__name__, exc)
                time.sleep(1.0)
                continue
            raise

    candidates = getattr(resp, "candidates", None) or []
    if not candidates or not candidates[0].content or not candidates[0].content.parts:
        raise RuntimeError("Gemini TTS returned no audio parts")

    audio_part = candidates[0].content.parts[0]
    inline = getattr(audio_part, "inline_data", None)
    if not inline or not inline.data:
        raise RuntimeError("Gemini TTS part missing inline_data")

    raw_bytes = inline.data
    if isinstance(raw_bytes, str):
        raw_bytes = base64.b64decode(raw_bytes)

    if raw_bytes[:4] == b"RIFF":
        return raw_bytes, "audio/wav"
    return _wrap_pcm_as_wav(raw_bytes), "audio/wav"


async def _edge_synthesize(spoken_text: str, voice_id: str, rate_str: str) -> bytes:
    communicate = edge_tts.Communicate(spoken_text, voice=voice_id, rate=rate_str)
    buf = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            buf.write(chunk["data"])
    data = buf.getvalue()
    if not data:
        raise RuntimeError(f"Empty audio returned from edge-tts for voice {voice_id}")
    return data


async def _edge_tts_fallback(spoken_text: str, lang: str, gender: str, rate_str: str) -> tuple[bytes, str]:
    voice_cfg = VOICE_MAP[lang]
    voice_id = voice_cfg[gender]
    try:
        mp3_bytes = await _edge_synthesize(spoken_text, voice_id, rate_str)
    except Exception:
        if lang == "english" and gender == "female" and "female_fallback" in voice_cfg:
            mp3_bytes = await _edge_synthesize(spoken_text, voice_cfg["female_fallback"], rate_str)
        else:
            raise
    return mp3_bytes, "audio/mpeg"


async def synthesize_speech(
    text: str,
    language_pref: str = "hinglish",
    voice_gender: str = "female",
    speed: float = 1.0,
) -> tuple[bytes, str, str, str | None]:
    """Generates audio via 3-tier engine (Sarvam -> Gemini -> Edge) returning (bytes, media_type, engine, fallback_reason)."""
    lang = (language_pref or "hinglish").strip().lower()
    if lang not in VOICE_MAP:
        lang = "hinglish"

    gender = "male" if (voice_gender or "").strip().lower() == "male" else "female"
    rate_str = _format_rate(speed)
    cleaned = _clean_text_for_speech(text)
    if not cleaned:
        raise ValueError("No speakable text provided.")

    cache_key = (cleaned, lang, gender, rate_str)
    async with _cache_lock:
        if cache_key in _tts_cache:
            _tts_cache.move_to_end(cache_key)
            return _tts_cache[cache_key]

    spoken_text = await asyncio.to_thread(prepare_speech_text, cleaned, lang)

    audio_bytes: bytes | None = None
    media_type: str = "audio/wav"
    engine_name: str = "edge"
    fallback_reasons: list[str] = []

    # Tier 1: Sarvam AI bulbul:v3 (when SARVAM_API_KEY is set)
    if (os.getenv("SARVAM_API_KEY") or "").strip():
        try:
            audio_bytes, media_type = await _sarvam_tts(spoken_text, lang, gender, speed)
            engine_name = "sarvam"
        except Exception as exc:
            reason = _format_fallback_reason("sarvam", exc)
            fallback_reasons.append(reason)
            logger.warning("Sarvam TTS failed, falling through to Gemini TTS: %s", reason)

    # Tier 2: Gemini 3.8 Flash-Lite TTS (default out-of-the-box)
    if audio_bytes is None:
        try:
            audio_bytes, media_type = await asyncio.to_thread(
                _gemini_tts_sync, spoken_text, lang, gender, speed
            )
            engine_name = "gemini"
        except Exception as exc:
            reason = _format_fallback_reason("gemini", exc)
            fallback_reasons.append(reason)
            logger.warning("Gemini TTS failed, falling through to edge-tts: %s", reason)

    # Tier 3: Edge-TTS silent fallback
    if audio_bytes is None:
        audio_bytes, media_type = await _edge_tts_fallback(spoken_text, lang, gender, rate_str)
        engine_name = "edge"

    fallback_reason = "; ".join(fallback_reasons)[:120] if fallback_reasons else None
    result = (audio_bytes, media_type, engine_name, fallback_reason)
    async with _cache_lock:
        _tts_cache[cache_key] = result
        _tts_cache.move_to_end(cache_key)
        if len(_tts_cache) > _TTS_CACHE_MAX:
            _tts_cache.popitem(last=False)

    return result


async def synthesize_speech_with_engine(
    text: str,
    language_pref: str = "hinglish",
    voice_gender: str = "female",
    speed: float = 1.0,
) -> tuple[bytes, str, str, str | None]:
    return await synthesize_speech(
        text=text,
        language_pref=language_pref,
        voice_gender=voice_gender,
        speed=speed,
    )
