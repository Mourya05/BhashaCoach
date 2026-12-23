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
from app.pricing import (
    compute_edge_tts_cost_paise,
    compute_gemini_tts_cost_paise,
    compute_sarvam_tts_cost_paise,
)

logger = logging.getLogger(__name__)

# Dedicated v1beta client required for Gemini TTS (12s timeout in ms)
tts_client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options={"api_version": "v1beta", "timeout": 12000},
)

# 5-minute circuit breaker for Gemini TTS 429 RESOURCE_EXHAUSTED
_gemini_tts_blocked_until: float = 0.0

SARVAM_LANG_MAP = {
    "hinglish": "hi-IN",
    "tenglish": "te-IN",
    "tanglish": "ta-IN",
    "marathi": "mr-IN",
    "english": "en-IN",
}

SARVAM_V4_SPEAKERS = {
    "hinglish": {"female": "ishita_enhi_companion", "male": "shubh_enhi_companion"},
    "tenglish": {"female": "sravani_te_companion", "male": "charan_te_companion"},
    "tanglish": {"female": "thenmozhi_ta_customer", "male": "arun_ta_customer"},
    "marathi": {"female": "ishita_mr_conversational", "male": "nilesh_mr_conversation"},
    "english": {"female": "aparna_en_edtech", "male": "dev_en_conversational"},
}

SARVAM_V3_SPEAKERS = {
    "hinglish": {"female": "priya", "male": "shubh"},
    "tenglish": {"female": "neha", "male": "shubh"},
    "tanglish": {"female": "ishita", "male": "ratan"},
    "marathi": {"female": "priya", "male": "ratan"},
    "english": {"female": "ishita", "male": "ratan"},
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
_BRACKET_RE = re.compile(r"\[([^\[\]]{1,30})\]")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u27BF"
    "]+",
    flags=re.UNICODE,
)

# 128-entry in-memory LRU cache: key -> (audio_bytes, media_type, engine_name, script_mode, fallback_reason)
_TTS_CACHE_MAX = 128
_tts_cache: OrderedDict[tuple[str, str, str, str], tuple[bytes, str, str, str, str | None]] = OrderedDict()
_cache_lock = asyncio.Lock()

# 256-entry in-memory LRU cache for native-script normalization: key -> (normalized_text, script_mode)
_NORM_CACHE_MAX = 256
_norm_cache: OrderedDict[tuple[str, str], tuple[str, str]] = OrderedDict()
_norm_lock = threading.Lock()
_NATIVE_SCRIPT_RE = re.compile(r"[\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F]")

_sarvam_http_client: httpx.AsyncClient | None = None


def _get_sarvam_client() -> httpx.AsyncClient:
    global _sarvam_http_client
    if _sarvam_http_client is None or _sarvam_http_client.is_closed:
        _sarvam_http_client = httpx.AsyncClient(timeout=15.0)
    return _sarvam_http_client


async def close_tts_client() -> None:
    global _sarvam_http_client
    if _sarvam_http_client is not None and not _sarvam_http_client.is_closed:
        await _sarvam_http_client.aclose()
    _sarvam_http_client = None


def _clean_text_for_speech(text: str) -> str:
    cleaned = _URL_RE.sub("", text or "")
    cleaned = _EMOJI_RE.sub("", cleaned)
    cleaned = _BRACKET_RE.sub(lambda m: "your " + m.group(1).lower() if m.group(1).lower() == "city" else m.group(1), cleaned)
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
        f"Remove any brackets and turn placeholders into natural spoken words.\n"
        f"Example: {example}\n"
        f"Return ONLY the normalized spoken string with no quotes and no explanation."
    )
    resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=cleaned_text,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.0,
            max_output_tokens=250,
            thinking_config={"thinking_level": "minimal"},
        ),
    )
    normalized = (resp.text or "").strip().strip('"').strip("'")
    return normalized or cleaned_text


def _prepare_speech_text_with_mode(text: str, language_pref: str) -> tuple[str, str]:
    """Cleans markdown/emojis and normalizes Romanized Indic words to native script. Returns (text, script_mode)."""
    cleaned = _clean_text_for_speech(text)
    if not cleaned:
        return "", "english"

    lang = (language_pref or "hinglish").strip().lower()
    if lang == "english" or lang not in NATIVE_SCRIPT_TARGETS:
        return cleaned, "english"

    if _NATIVE_SCRIPT_RE.search(cleaned):
        return cleaned, "native"

    cache_key = (cleaned, lang)
    with _norm_lock:
        if cache_key in _norm_cache:
            _norm_cache.move_to_end(cache_key)
            return _norm_cache[cache_key]

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_normalize_with_gemini, cleaned, lang)
            normalized = future.result(timeout=9.0)
    except Exception as exc:
        logger.warning("prepare_speech_text fallback for %s (%s): %s", lang, type(exc).__name__, exc)
        normalized = cleaned

    if _NATIVE_SCRIPT_RE.search(normalized):
        script_mode = "native"
    else:
        logger.warning("prepare_speech_text returned Romanized text for %s, marking romanized-fallback", lang)
        script_mode = "romanized-fallback"

    result = (normalized, script_mode)
    with _norm_lock:
        _norm_cache[cache_key] = result
        _norm_cache.move_to_end(cache_key)
        if len(_norm_cache) > _NORM_CACHE_MAX:
            _norm_cache.popitem(last=False)
    return result


def prepare_speech_text(text: str, language_pref: str) -> str:
    spoken, _ = _prepare_speech_text_with_mode(text, language_pref)
    return spoken


async def _sarvam_stream_tts(
    spoken_text: str,
    lang: str,
    gender: str,
    speed: float,
) -> tuple[bytes, str, str, str]:
    sarvam_key = (os.getenv("SARVAM_API_KEY") or "").strip()
    if not sarvam_key:
        raise RuntimeError("SARVAM_API_KEY not configured")

    pace = max(0.6, min(1.5, 0.95 * float(speed or 1.0)))
    lang_code = SARVAM_LANG_MAP.get(lang, "hi-IN")
    headers = {
        "api-subscription-key": sarvam_key,
        "Content-Type": "application/json",
    }
    http = _get_sarvam_client()

    v4_speaker = SARVAM_V4_SPEAKERS.get(lang, SARVAM_V4_SPEAKERS["hinglish"])[gender]
    v4_payload = {
        "text": spoken_text,
        "language_code": lang_code,
        "model": "bulbul:v4-flash",
        "speaker": v4_speaker,
        "pace": pace,
        "output_audio_codec": "mp3",
        "speech_sample_rate": 22050,
        "enable_preprocessing": True,
        "temperature": 0.65,
    }

    async with http.stream("POST", "https://api.sarvam.ai/text-to-speech/stream", headers=headers, json=v4_payload) as resp:
        if resp.status_code not in (400, 404):
            resp.raise_for_status()
            buf = io.BytesIO()
            async for chunk in resp.aiter_bytes():
                if chunk:
                    buf.write(chunk)
            mp3_bytes = buf.getvalue()
            if not mp3_bytes:
                raise RuntimeError("Sarvam bulbul:v4-flash stream returned empty audio")
            return mp3_bytes, "audio/mpeg", "bulbul:v4-flash", v4_speaker

        err_body = (await resp.aread()).decode("utf-8", errors="ignore")
        logger.warning("Sarvam bulbul:v4-flash returned %s (%s), falling back to bulbul:v3", resp.status_code, err_body[:120])

    # Fallback to bulbul:v3 only if bulbul:v4-flash returns 400/404
    v3_speaker = SARVAM_V3_SPEAKERS.get(lang, SARVAM_V3_SPEAKERS["hinglish"])[gender]
    v3_payload = {
        "text": spoken_text,
        "language_code": lang_code,
        "model": "bulbul:v3",
        "speaker": v3_speaker,
        "pace": max(0.7, min(1.4, pace)),
        "output_audio_codec": "mp3",
    }
    resp_v3 = await http.post("https://api.sarvam.ai/text-to-speech", headers=headers, json=v3_payload)
    resp_v3.raise_for_status()
    audios = resp_v3.json().get("audios") or []
    if not audios:
        raise RuntimeError("Sarvam bulbul:v3 returned empty audios list")
    mp3_bytes = base64.b64decode(audios[0])
    if not mp3_bytes:
        raise RuntimeError("Sarvam bulbul:v3 decoded empty audio")
    return mp3_bytes, "audio/mpeg", "bulbul:v3", v3_speaker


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


def _gemini_tts_sync(spoken_text: str, lang: str, gender: str, speed: float) -> tuple[bytes, str, float]:
    global _gemini_tts_blocked_until
    if time.monotonic() < _gemini_tts_blocked_until:
        raise RuntimeError("Gemini TTS circuit breaker active (429 cooldown)")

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
            code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
            msg_lower = str(exc or "").lower()
            if code == 429 or "resource_exhausted" in msg_lower:
                _gemini_tts_blocked_until = time.monotonic() + 300.0
                logger.warning("Gemini TTS 429 RESOURCE_EXHAUSTED: activating 5-minute circuit breaker")
                raise
            if attempt == 0 and code == 503:
                logger.warning("Gemini TTS 503, retrying once in 1.0s")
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
        wav_bytes = raw_bytes
    else:
        wav_bytes = _wrap_pcm_as_wav(raw_bytes)

    usage = getattr(resp, "usage_metadata", None)
    in_tok = getattr(usage, "prompt_token_count", 0) or 0
    out_tok = getattr(usage, "candidates_token_count", 0) or 0
    cost_paise = compute_gemini_tts_cost_paise(
        text_input_tokens=in_tok,
        audio_output_tokens=out_tok,
        audio_bytes=len(wav_bytes),
        text_chars=len(spoken_text),
    )
    return wav_bytes, "audio/wav", cost_paise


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


async def synthesize_speech_detailed(
    text: str,
    language_pref: str = "hinglish",
    voice_gender: str = "female",
    speed: float = 1.0,
) -> dict:
    """Synthesizes audio with detailed timing, script_mode, engine, model, speaker, and fallback_reason."""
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
            cached_bytes, cached_mt, cached_eng, cached_mode, cached_fb = _tts_cache[cache_key]
            return {
                "audio_bytes": cached_bytes,
                "media_type": cached_mt,
                "engine": cached_eng,
                "script_mode": cached_mode,
                "fallback_reason": cached_fb,
                "norm_ms": 0,
                "synth_ms": 0,
                "tts_cost_paise": 0.0,
                "cached": True,
                "spoken_text": cleaned,
                "model": "cache",
                "speaker": "cache",
            }

    norm_t0 = time.perf_counter()
    spoken_text, script_mode = await asyncio.to_thread(_prepare_speech_text_with_mode, cleaned, lang)
    norm_ms = int((time.perf_counter() - norm_t0) * 1000)

    synth_t0 = time.perf_counter()
    audio_bytes: bytes | None = None
    media_type: str = "audio/mpeg"
    engine_name: str = "edge"
    model_used: str = "edge-tts"
    speaker_used: str = VOICE_MAP[lang][gender]
    tts_cost_paise: float = 0.0
    fallback_reasons: list[str] = []

    tts_primary = os.getenv("TTS_PRIMARY", "sarvam").strip().lower()
    has_sarvam = bool((os.getenv("SARVAM_API_KEY") or "").strip())

    tier_order = ["gemini", "sarvam"] if tts_primary == "gemini" else ["sarvam", "gemini"]

    for tier in tier_order:
        if audio_bytes is not None:
            break
        if tier == "sarvam":
            if not has_sarvam:
                continue
            try:
                audio_bytes, media_type, model_used, speaker_used = await _sarvam_stream_tts(
                    spoken_text, lang, gender, speed
                )
                engine_name = "sarvam"
                tts_cost_paise = compute_sarvam_tts_cost_paise(len(spoken_text), model=model_used)
            except Exception as exc:
                reason = _format_fallback_reason("sarvam", exc)
                fallback_reasons.append(reason)
                logger.warning("Sarvam TTS failed: %s", reason)
        elif tier == "gemini":
            try:
                audio_bytes, media_type, tts_cost_paise = await asyncio.to_thread(
                    _gemini_tts_sync, spoken_text, lang, gender, speed
                )
                engine_name = "gemini"
                model_used = "gemini-3.8-flash-lite-tts"
                speaker_used = GEMINI_VOICES.get(gender, "Aoede")
            except Exception as exc:
                reason = _format_fallback_reason("gemini", exc)
                fallback_reasons.append(reason)
                logger.warning("Gemini TTS failed: %s", reason)

    if audio_bytes is None:
        audio_bytes, media_type = await _edge_tts_fallback(spoken_text, lang, gender, rate_str)
        engine_name = "edge"
        model_used = "edge-tts"
        speaker_used = VOICE_MAP[lang][gender]
        tts_cost_paise = compute_edge_tts_cost_paise()

    synth_ms = int((time.perf_counter() - synth_t0) * 1000)
    fallback_reason = "; ".join(fallback_reasons)[:120] if fallback_reasons else None

    cache_val = (audio_bytes, media_type, engine_name, script_mode, fallback_reason)
    async with _cache_lock:
        _tts_cache[cache_key] = cache_val
        _tts_cache.move_to_end(cache_key)
        if len(_tts_cache) > _TTS_CACHE_MAX:
            _tts_cache.popitem(last=False)

    return {
        "audio_bytes": audio_bytes,
        "media_type": media_type,
        "engine": engine_name,
        "script_mode": script_mode,
        "fallback_reason": fallback_reason,
        "norm_ms": norm_ms,
        "synth_ms": synth_ms,
        "tts_cost_paise": tts_cost_paise,
        "cached": False,
        "spoken_text": spoken_text,
        "model": model_used,
        "speaker": speaker_used,
    }


async def synthesize_speech(
    text: str,
    language_pref: str = "hinglish",
    voice_gender: str = "female",
    speed: float = 1.0,
) -> tuple[bytes, str, str, str | None]:
    res = await synthesize_speech_detailed(
        text=text,
        language_pref=language_pref,
        voice_gender=voice_gender,
        speed=speed,
    )
    return res["audio_bytes"], res["media_type"], res["engine"], res["fallback_reason"]
