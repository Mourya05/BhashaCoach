from pathlib import Path
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google.genai import types
from pydantic import BaseModel

from app.agent import client, run_turn
from app.db import get_memory_snapshot, init_db

app = FastAPI(title="BhashaCoach API")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.on_event("startup")
def on_startup():
    init_db()


class ChatRequest(BaseModel):
    user_id: str = "demo_user"
    message: str
    prompt_version: str = "v2_structured"


@app.get("/")
def serve_ui():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/profile/{user_id}")
def get_profile(user_id: str):
    return get_memory_snapshot(user_id)


@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    result = run_turn(
        user_id=req.user_id,
        user_message=req.message,
        prompt_version=req.prompt_version,
    )
    return result


@app.post("/voice")
async def voice_endpoint(
    user_id: str = Form("demo_user"),
    audio: UploadFile = File(...),
):
    audio_bytes = await audio.read()
    mime_type = audio.content_type or "audio/webm"

    # Transcribe Hinglish voice note using Gemini's native audio support
    transcribe_resp = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
            "Transcribe this Indian user's Hindi/Hinglish/English audio accurately in Latin script (Hinglish). Return ONLY the transcript, nothing else.",
        ],
    )
    transcript = (transcribe_resp.text or "").strip()
    result = run_turn(user_id=user_id, user_message=transcript)
    return {"transcript": transcript, **result}