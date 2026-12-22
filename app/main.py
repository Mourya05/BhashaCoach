from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google.genai import types
from pydantic import BaseModel

from app.agent import client, run_turn
from app.db import (
    clear_chat_history,
    delete_session,
    get_memory_snapshot,
    init_db,
    register_or_login,
    resolve_mistake,
    update_preferences,
    verify_session,
)
from app.guardrails import check_input_guardrail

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


class AuthRequest(BaseModel):
    user_id: str
    pin: str
    name: str = ""
    language_pref: str = "hinglish"
    goal: str = "interview_intro"


class PreferencesRequest(BaseModel):
    user_id: str
    language_pref: Optional[str] = None
    goal: Optional[str] = None


class ChatRequest(BaseModel):
    user_id: str = "demo_user"
    message: str
    prompt_version: str = "v3_optimized"


def _validate_session(x_session_token: Optional[str], expected_user_id: str, required: bool = True) -> None:
    if not x_session_token:
        if required:
            raise HTTPException(status_code=401, detail="Missing X-Session-Token header.")
        return
    token_user = verify_session(x_session_token)
    if not token_user or token_user != expected_user_id:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")


@app.get("/")
def serve_ui():
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/auth")
def auth_endpoint(req: AuthRequest):
    try:
        return register_or_login(
            user_id=req.user_id,
            pin=req.pin,
            name=req.name,
            language_pref=req.language_pref,
            goal=req.goal,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=401, detail=str(e))


@app.post("/logout")
def logout_endpoint(x_session_token: Optional[str] = Header(default=None)):
    if x_session_token:
        delete_session(x_session_token)
    return {"status": "logged_out"}


@app.get("/profile/{user_id}")
def get_profile(user_id: str):
    return get_memory_snapshot(user_id)


@app.post("/preferences")
def preferences_endpoint(
    req: PreferencesRequest,
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, req.user_id, required=True)
    try:
        profile = update_preferences(
            user_id=req.user_id,
            language_pref=req.language_pref,
            goal=req.goal,
        )
        return {"status": "updated", "profile": profile}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/chat")
def chat_endpoint(
    req: ChatRequest,
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, req.user_id, required=False)
    result = run_turn(
        user_id=req.user_id,
        user_message=req.message,
        prompt_version=req.prompt_version,
    )
    return result


@app.post("/voice")
async def voice_endpoint(
    user_id: str = Form("demo_user"),
    language_pref: str = Form("hinglish"),
    audio: UploadFile = File(...),
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, user_id, required=False)
    audio_bytes = await audio.read()
    if not audio_bytes or len(audio_bytes) < 100:
        raise HTTPException(status_code=400, detail="Audio recording was empty. Please speak clearly and try again.")

    mime_type = audio.content_type or "audio/webm"
    lang_key = (language_pref or "hinglish").strip().lower()
    transcribe_prompt = VOICE_TRANSCRIPTION_PROMPTS.get(lang_key, VOICE_TRANSCRIPTION_PROMPTS["hinglish"])

    try:
        transcribe_resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                transcribe_prompt,
            ],
        )
        transcript = (transcribe_resp.text or "").strip()
    except Exception:
        raise HTTPException(status_code=400, detail="Could not process audio. Please try recording again.")

    if not transcript:
        guard = check_input_guardrail("", language_pref=lang_key)
        return {
            "transcript": "",
            "reply": guard["redirect_reply"],
            "tools_called": [],
            "guardrail_triggered": "empty_audio",
            "latency_ms": 0,
            "cost_paise": 0.0,
            "word_count": len(guard["redirect_reply"].split()),
            "xp_earned": 0,
            "mistake_logged": False,
        }

    result = run_turn(user_id=user_id, user_message=transcript)
    return {"transcript": transcript, **result}


@app.post("/mistakes/{user_id}/{mistake_id}/resolve")
def resolve_mistake_endpoint(
    user_id: str,
    mistake_id: int,
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, user_id, required=True)
    try:
        return resolve_mistake(user_id=user_id, mistake_id=mistake_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/history/{user_id}/clear")
def clear_history_endpoint(
    user_id: str,
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, user_id, required=True)
    return clear_chat_history(user_id=user_id)



@app.post("/mistakes/{user_id}/{mistake_id}/resolve")
def resolve_mistake_endpoint(
    user_id: str,
    mistake_id: int,
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, user_id, required=True)
    try:
        return resolve_mistake(user_id=user_id, mistake_id=mistake_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/history/{user_id}/clear")
def clear_history_endpoint(
    user_id: str,
    x_session_token: Optional[str] = Header(default=None),
):
    _validate_session(x_session_token, user_id, required=True)
    return clear_chat_history(user_id=user_id)