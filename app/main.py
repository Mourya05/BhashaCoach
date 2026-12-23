import asyncio
import os
import time
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agent import client, run_turn
from app.auth import (
    close_auth_client,
    supabase_login,
    supabase_logout,
    supabase_refresh_token,
    supabase_resend_verification,
    supabase_signup,
    verify_access_token,
)
from app.db import (
    add_user_cost_paise,
    clear_chat_history,
    close_db,
    create_session,
    delete_session,
    get_db_backend,
    get_memory_snapshot,
    get_or_create_user,
    get_session,
    get_session_messages,
    init_db,
    list_sessions,
    ping_db,
    resolve_mistake,
    sync_supabase_user,
    update_preferences,
    update_session_meta,
)
from app.guardrails import check_input_guardrail
from app.pricing import compute_gemini_llm_cost_paise
from app.ratelimit import get_client_ip, rate_limiter
from app.tts import close_tts_client, synthesize_speech_detailed

PRODUCTION_PROMPT_VERSION = "v3_optimized"
MAX_VOICE_BYTES = 5 * 1024 * 1024  # 5 MB

app = FastAPI(title="BhashaCoach API")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

VOICE_TRANSCRIPTION_PROMPTS = {
    "hinglish": (
        "Transcribe this Indian learner's Hindi/Hinglish/English audio accurately in Latin script (Hinglish). "
        "Return ONLY the transcript, nothing else. If silent or unintelligible, return empty text."
    ),
    "tenglish": (
        "Transcribe this Indian learner's Telugu/Tenglish/English audio accurately in Latin script (Tenglish, using English letters). "
        "Return ONLY the transcript, nothing else. If silent or unintelligible, return empty text."
    ),
    "tanglish": (
        "Transcribe this Indian learner's Tamil/Tanglish/English audio accurately in Latin script (Tanglish, using English letters). "
        "Return ONLY the transcript, nothing else. If silent or unintelligible, return empty text."
    ),
    "marathi": (
        "Transcribe this Indian learner's Marathi/English audio accurately in Latin script (Romanized Marathi + English). "
        "Return ONLY the transcript, nothing else. If silent or unintelligible, return empty text."
    ),
    "english": (
        "Transcribe this Indian learner's English audio accurately in plain English. "
        "Return ONLY the transcript, nothing else. If silent or unintelligible, return empty text."
    ),
}


@app.on_event("startup")
def on_startup():
    init_db()


@app.on_event("shutdown")
async def on_shutdown():
    close_db()
    await close_auth_client()
    await close_tts_client()


@app.get("/health")
async def health_check():
    try:
        backend = await asyncio.to_thread(ping_db)
        return {"status": "ok", "db_backend": backend}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "db_backend": get_db_backend()},
        )


def _get_redirect_url(request: Request) -> str:
    app_url = (os.getenv("APP_URL") or "").strip().rstrip("/")
    if app_url:
        return app_url
    return str(request.base_url).rstrip("/")


def _extract_bearer(authorization: Optional[str]) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header.")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Empty Bearer token.")
    return token


async def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    token = _extract_bearer(authorization)
    user = await verify_access_token(token)
    await asyncio.to_thread(sync_supabase_user, user["id"], user.get("email", ""), user.get("name", ""))
    return user


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ResendRequest(BaseModel):
    email: str


class RefreshRequest(BaseModel):
    refresh_token: str


class PreferencesRequest(BaseModel):
    language_pref: Optional[str] = None
    goal: Optional[str] = None
    voice_gender: Optional[str] = None


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=1000)
    session_id: Optional[str] = None
    topic: Optional[str] = None
    language_pref: Optional[str] = None

    @field_validator("message")
    @classmethod
    def strip_non_empty_message(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned


class CreateSessionRequest(BaseModel):
    topic: str = "general"
    language_pref: Optional[str] = None
    title: Optional[str] = None


class UpdateSessionRequest(BaseModel):
    title: str


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=600)
    session_id: Optional[str] = None
    language_pref: Optional[str] = None
    voice_gender: Optional[str] = None
    speed: float = 1.0

    @field_validator("text")
    @classmethod
    def strip_non_empty_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Text cannot be empty.")
        return cleaned


@app.get("/")
def serve_ui():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/auth/signup")
async def signup_endpoint(req: SignupRequest, request: Request):
    rate_limiter.check(f"auth:{get_client_ip(request)}", [(10, 60)])
    redirect_to = _get_redirect_url(request)
    res = await supabase_signup(
        email=req.email,
        password=req.password,
        name=req.name,
        redirect_to=redirect_to,
    )
    if res.get("user", {}).get("id"):
        await asyncio.to_thread(sync_supabase_user, res["user"]["id"], res["user"]["email"], res["user"]["name"])
    return res


@app.post("/auth/login")
async def login_endpoint(req: LoginRequest, request: Request):
    rate_limiter.check(f"auth:{get_client_ip(request)}", [(10, 60)])
    res = await supabase_login(email=req.email, password=req.password)
    user = res["user"]
    await asyncio.to_thread(sync_supabase_user, user["id"], user["email"], user["name"])
    snapshot = await asyncio.to_thread(get_memory_snapshot, user["id"])
    return {
        "access_token": res["access_token"],
        "refresh_token": res["refresh_token"],
        "user": user,
        "snapshot": snapshot,
    }


@app.post("/auth/resend")
async def resend_endpoint(req: ResendRequest, request: Request):
    rate_limiter.check(f"auth:{get_client_ip(request)}", [(10, 60)])
    redirect_to = _get_redirect_url(request)
    return await supabase_resend_verification(email=req.email, redirect_to=redirect_to)


@app.post("/auth/refresh")
async def refresh_endpoint(req: RefreshRequest):
    return await supabase_refresh_token(refresh_token=req.refresh_token)


@app.get("/auth/me")
async def me_endpoint(current_user: dict = Depends(get_current_user)):
    snapshot = await asyncio.to_thread(get_memory_snapshot, current_user["id"])
    return {
        "user": current_user,
        "snapshot": snapshot,
    }


@app.post("/auth/logout")
async def logout_endpoint(authorization: Optional[str] = Header(default=None)):
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        await supabase_logout(token)
    return {"status": "logged_out"}


@app.get("/profile")
async def get_profile(response: Response, current_user: dict = Depends(get_current_user)):
    t0 = time.perf_counter()
    snap = await asyncio.to_thread(get_memory_snapshot, current_user["id"])
    dur = int((time.perf_counter() - t0) * 1000)
    response.headers["Server-Timing"] = f"db;dur={dur}, total;dur={dur}"
    return snap


@app.get("/profile/{user_id}")
async def get_profile_by_id(user_id: str, current_user: dict = Depends(get_current_user)):
    if user_id != current_user["id"]:
        raise HTTPException(status_code=403, detail="Access denied.")
    return await asyncio.to_thread(get_memory_snapshot, current_user["id"])


@app.post("/preferences")
async def preferences_endpoint(
    req: PreferencesRequest,
    current_user: dict = Depends(get_current_user),
):
    try:
        profile = await asyncio.to_thread(
            update_preferences,
            user_id=current_user["id"],
            language_pref=req.language_pref,
            goal=req.goal,
            voice_gender=req.voice_gender,
        )
        return {"status": "updated", "profile": profile}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/sessions")
async def list_sessions_endpoint(response: Response, current_user: dict = Depends(get_current_user)):
    t0 = time.perf_counter()
    sessions = await asyncio.to_thread(list_sessions, current_user["id"])
    dur = int((time.perf_counter() - t0) * 1000)
    response.headers["Server-Timing"] = f"db;dur={dur}, total;dur={dur}"
    return {"sessions": sessions}


@app.post("/sessions")
async def create_session_endpoint(
    req: CreateSessionRequest,
    current_user: dict = Depends(get_current_user),
):
    sess = await asyncio.to_thread(
        create_session,
        user_id=current_user["id"],
        topic=req.topic,
        language_pref=req.language_pref,
        title=req.title,
    )
    return {"session": sess}


@app.get("/sessions/{session_id}/messages")
async def get_session_messages_endpoint(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    sess = await asyncio.to_thread(get_session, current_user["id"], session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    messages = await asyncio.to_thread(get_session_messages, current_user["id"], session_id)
    return {"session": sess, "messages": messages}


@app.patch("/sessions/{session_id}")
async def update_session_endpoint(
    session_id: str,
    req: UpdateSessionRequest,
    current_user: dict = Depends(get_current_user),
):
    clean_title = (req.title or "").strip()
    if not clean_title or len(clean_title) > 60:
        raise HTTPException(status_code=400, detail="Title must be 1-60 characters.")
    sess = await asyncio.to_thread(get_session, current_user["id"], session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    updated = await asyncio.to_thread(
        update_session_meta,
        current_user["id"],
        session_id,
        title=clean_title,
        touch=False,
    )
    return {"session": updated}


@app.delete("/sessions/{session_id}")
async def delete_session_endpoint(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    deleted = await asyncio.to_thread(delete_session, current_user["id"], session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {"status": "deleted", "session_id": session_id}


def _resolve_or_create_session(user_id: str, session_id: Optional[str], topic: Optional[str]) -> dict:
    if session_id:
        sess = get_session(user_id, session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        return sess
    return create_session(user_id=user_id, topic=topic or "general")


@app.post("/chat")
async def chat_endpoint(
    req: ChatRequest,
    response: Response,
    current_user: dict = Depends(get_current_user),
):
    rate_limiter.check(f"chat:{current_user['id']}", [(20, 60), (150, 86400)])
    t0 = time.perf_counter()
    sess = await asyncio.to_thread(_resolve_or_create_session, current_user["id"], req.session_id, req.topic)
    sess_ms = int((time.perf_counter() - t0) * 1000)

    result = await asyncio.to_thread(
        run_turn,
        user_id=current_user["id"],
        user_message=req.message,
        prompt_version=PRODUCTION_PROMPT_VERSION,
        session_id=sess["id"],
        topic=req.topic,
        language_pref=req.language_pref or sess.get("language_pref"),
    )
    db_ms = sess_ms + int(result.get("db_ms", 0))
    llm_ms = int(result.get("llm_ms", 0))
    total_ms = int((time.perf_counter() - t0) * 1000)
    response.headers["Server-Timing"] = f"db;dur={db_ms}, llm;dur={llm_ms}, total;dur={total_ms}"
    return {
        **result,
        "session_id": sess["id"],
        "session_title": result.get("session_title") or sess["title"],
    }


@app.post("/voice")
async def voice_endpoint(
    request: Request,
    response: Response,
    audio: UploadFile = File(...),
    language_pref: Optional[str] = Form(default=None),
    session_id: Optional[str] = Form(default=None),
    topic: Optional[str] = Form(default=None),
    current_user: dict = Depends(get_current_user),
):
    rate_limiter.check(f"voice:{current_user['id']}", [(10, 60), (60, 86400)])

    content_len = request.headers.get("content-length")
    if content_len:
        try:
            if int(content_len) > MAX_VOICE_BYTES + 16384:
                raise HTTPException(status_code=413, detail="Audio file exceeds 5 MB limit.")
        except ValueError:
            pass

    audio_bytes = await audio.read(MAX_VOICE_BYTES + 1)
    if len(audio_bytes) > MAX_VOICE_BYTES:
        raise HTTPException(status_code=413, detail="Audio file exceeds 5 MB limit.")
    if not audio_bytes or len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio recording was empty. Please speak clearly and try again.")

    t0 = time.perf_counter()
    sess = await asyncio.to_thread(_resolve_or_create_session, current_user["id"], session_id, topic)

    lang_key = (language_pref or sess.get("language_pref") or "").strip().lower()
    if not lang_key:
        profile = await asyncio.to_thread(get_or_create_user, current_user["id"])
        lang_key = (profile.get("language_pref") or "hinglish").strip().lower()
    mime_type = audio.content_type or "audio/webm"
    transcribe_prompt = VOICE_TRANSCRIPTION_PROMPTS.get(lang_key, VOICE_TRANSCRIPTION_PROMPTS["hinglish"])

    stt_t0 = time.perf_counter()
    try:
        transcribe_resp = await asyncio.to_thread(
            client.models.generate_content,
            model="gemini-3.5-flash-lite",
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                transcribe_prompt,
            ],
        )
        transcript = (transcribe_resp.text or "").strip()
    except Exception:
        raise HTTPException(status_code=400, detail="Could not process audio. Please try recording again.")
    stt_ms = int((time.perf_counter() - stt_t0) * 1000)

    stt_usage = getattr(transcribe_resp, "usage_metadata", None)
    stt_cost_paise = compute_gemini_llm_cost_paise(
        input_tokens=getattr(stt_usage, "prompt_token_count", 0) or 0,
        output_tokens=getattr(stt_usage, "candidates_token_count", 0) or 0,
        thoughts_tokens=getattr(stt_usage, "thoughts_token_count", 0) or 0,
    )
    if stt_cost_paise > 0:
        await asyncio.to_thread(add_user_cost_paise, current_user["id"], stt_cost_paise)

    if not transcript:
        guard = check_input_guardrail("", language_pref=lang_key)
        total_ms = int((time.perf_counter() - t0) * 1000)
        response.headers["Server-Timing"] = f"stt;dur={stt_ms}, total;dur={total_ms}"
        safe_reply = guard.safe_reply or ""
        return {
            "transcript": "",
            "reply": safe_reply,
            "tools_called": [],
            "guardrail_triggered": "empty_audio",
            "latency_ms": 0,
            "cost_paise": stt_cost_paise,
            "word_count": len(safe_reply.split()),
            "xp_earned": 0,
            "mistake_logged": False,
            "session_id": sess["id"],
            "session_title": sess["title"],
        }

    result = await asyncio.to_thread(
        run_turn,
        user_id=current_user["id"],
        user_message=transcript,
        prompt_version=PRODUCTION_PROMPT_VERSION,
        session_id=sess["id"],
        topic=topic,
        language_pref=lang_key,
    )
    result["cost_paise"] = round(float(result.get("cost_paise") or 0.0) + stt_cost_paise, 4)
    db_ms = int(result.get("db_ms", 0))
    llm_ms = stt_ms + int(result.get("llm_ms", 0))
    total_ms = int((time.perf_counter() - t0) * 1000)
    response.headers["Server-Timing"] = f"db;dur={db_ms}, llm;dur={llm_ms}, total;dur={total_ms}"
    return {
        "transcript": transcript,
        **result,
        "session_id": sess["id"],
        "session_title": result.get("session_title") or sess["title"],
    }


@app.post("/tts")
async def tts_endpoint(
    req: TTSRequest,
    current_user: dict = Depends(get_current_user),
):
    rate_limiter.check(f"tts:{current_user['id']}", [(20, 60), (120, 86400)])
    t0 = time.perf_counter()
    lang = req.language_pref
    gender = req.voice_gender
    db_ms = 0

    if not lang and req.session_id:
        db_t0 = time.perf_counter()
        sess = await asyncio.to_thread(get_session, current_user["id"], req.session_id)
        db_ms += int((time.perf_counter() - db_t0) * 1000)
        if sess:
            lang = sess.get("language_pref")

    if not lang or not gender:
        db_t0 = time.perf_counter()
        profile = await asyncio.to_thread(get_or_create_user, current_user["id"])
        db_ms += int((time.perf_counter() - db_t0) * 1000)
        lang = lang or profile.get("language_pref", "hinglish")
        gender = gender or profile.get("voice_gender", "female")

    try:
        tts_res = await synthesize_speech_detailed(
            text=req.text,
            language_pref=lang,
            voice_gender=gender,
            speed=req.speed,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Voice synthesis failed: {e}")

    tts_cost_paise = float(tts_res.get("tts_cost_paise") or 0.0)
    if tts_cost_paise > 0 and not tts_res.get("cached"):
        await asyncio.to_thread(add_user_cost_paise, current_user["id"], tts_cost_paise)

    total_ms = int((time.perf_counter() - t0) * 1000)
    headers = {
        "X-TTS-Engine": tts_res["engine"],
        "X-TTS-Script-Mode": tts_res["script_mode"],
        "X-TTS-Cost-Paise": f"{tts_cost_paise:.4f}",
        "Server-Timing": (
            f"db;dur={db_ms}, norm;dur={tts_res['norm_ms']}, "
            f"synth;dur={tts_res['synth_ms']}, total;dur={total_ms}"
        ),
    }
    if tts_res["fallback_reason"]:
        headers["X-TTS-Fallback-Reason"] = tts_res["fallback_reason"]

    return Response(
        content=tts_res["audio_bytes"],
        media_type=tts_res["media_type"],
        headers=headers,
    )


@app.post("/mistakes/{mistake_id}/resolve")
async def resolve_mistake_endpoint(
    mistake_id: int,
    current_user: dict = Depends(get_current_user),
):
    try:
        return await asyncio.to_thread(resolve_mistake, user_id=current_user["id"], mistake_id=mistake_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/history/clear")
async def clear_history_endpoint(current_user: dict = Depends(get_current_user)):
    return await asyncio.to_thread(clear_chat_history, user_id=current_user["id"])
