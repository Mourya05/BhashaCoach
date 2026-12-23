"""Single source of truth for BhashaCoach LLM & Speech unit economics (in INR paise)."""

USD_TO_INR = 86.0
PAISE_PER_USD = USD_TO_INR * 100.0  # 8600.0 paise per USD

# gemini-3.5-flash-lite: $0.30 / 1M input tokens, $2.50 / 1M output tokens (candidates + thoughts)
FLASH_LITE_INPUT_USD_PER_1M = 0.30
FLASH_LITE_OUTPUT_USD_PER_1M = 2.50

# gemini-3.8-flash-lite-tts: $0.50 / 1M text input tokens, $6.00 / 1M audio output tokens (25 tok/sec)
GEMINI_TTS_INPUT_USD_PER_1M = 0.50
GEMINI_TTS_OUTPUT_USD_PER_1M = 6.00
GEMINI_TTS_AUDIO_TOKENS_PER_SEC = 25.0

# Sarvam AI published INR rates
SARVAM_V4_PAISE_PER_CHAR = 2000.0 / 10_000.0  # ₹20.0 / 10,000 chars = 0.20 paise/char
SARVAM_V3_PAISE_PER_CHAR = 3000.0 / 10_000.0  # ₹30.0 / 10,000 chars = 0.30 paise/char


def compute_gemini_llm_cost_paise(
    input_tokens: int,
    output_tokens: int,
    thoughts_tokens: int = 0,
) -> float:
    """Computes Gemini 3.5 Flash-Lite cost in INR paise, billing candidates + thoughts at output rate."""
    in_usd = (max(0, int(input_tokens or 0)) / 1_000_000.0) * FLASH_LITE_INPUT_USD_PER_1M
    billed_out = max(0, int(output_tokens or 0)) + max(0, int(thoughts_tokens or 0))
    out_usd = (billed_out / 1_000_000.0) * FLASH_LITE_OUTPUT_USD_PER_1M
    return round((in_usd + out_usd) * PAISE_PER_USD, 4)


def compute_gemini_tts_cost_paise(
    text_input_tokens: int = 0,
    audio_output_tokens: int = 0,
    audio_bytes: int = 0,
    text_chars: int = 0,
) -> float:
    """Computes Gemini 3.8 Flash-Lite TTS cost in INR paise (estimates tokens from WAV/text if metadata missing)."""
    in_tok = int(text_input_tokens or 0)
    if in_tok <= 0 and text_chars > 0:
        in_tok = max(1, text_chars // 4)

    out_tok = int(audio_output_tokens or 0)
    if out_tok <= 0 and audio_bytes > 44:
        # 24kHz, 16-bit mono PCM = 48,000 bytes/sec
        duration_sec = max(0.2, (audio_bytes - 44) / 48_000.0)
        out_tok = int(round(duration_sec * GEMINI_TTS_AUDIO_TOKENS_PER_SEC))

    in_usd = (in_tok / 1_000_000.0) * GEMINI_TTS_INPUT_USD_PER_1M
    out_usd = (out_tok / 1_000_000.0) * GEMINI_TTS_OUTPUT_USD_PER_1M
    return round((in_usd + out_usd) * PAISE_PER_USD, 4)


def compute_sarvam_tts_cost_paise(char_count: int, model: str = "bulbul:v4-flash") -> float:
    chars = max(0, int(char_count or 0))
    rate = SARVAM_V3_PAISE_PER_CHAR if "v3" in (model or "").lower() else SARVAM_V4_PAISE_PER_CHAR
    return round(chars * rate, 4)


def compute_edge_tts_cost_paise() -> float:
    return 0.0
