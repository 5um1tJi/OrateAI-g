import io
import random
from typing import Any
import edge_tts
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from graph import EVAL_GRAPH, TONE_OPTIONS, rewrite_speech_in_tone
from llm_client import transcribe_audio_groq
from telemetry import analyze_speech_telemetry

app = FastAPI(title="SpeakCoach AI", version="1.0.0")
app.mount("/static", StaticFiles(directory="static"), name="static")

TOPIC_BANK: dict[str, dict[str, list[str]]] = {
    "UPSC": {
        "Easy": [
            "Why is clean drinking water still a challenge in rural India?",
            "Should digital classrooms replace traditional textbooks in schools?",
        ],
        "Medium": [
            "Balance economic growth with ecological conservation in Himalayan infrastructure.",
            "How can cooperative federalism strengthen disaster response across states?",
        ],
        "Hard": [
            "Critically examine whether welfare subsidies crowd out long-term public capital expenditure.",
            "Discuss the ethical trade-offs of algorithmic governance in public service delivery.",
        ],
    },
    "Tech Interview": {
        "Easy": [
            "Explain the difference between a process and a thread to a junior developer.",
            "Walk me through what happens when you type a URL into a browser.",
        ],
        "Medium": [
            "Tell me about a bug you debugged that looked simple on the surface.",
            "When would you choose SQL over NoSQL, and what trade-offs matter most?",
        ],
        "Hard": [
            "Design a rate limiter for a public API handling bursty traffic without dropping VIP requests.",
            "How do you prevent LLM hallucinations and cold-start spikes in production pipelines?",
        ],
    },
    "Sales Interview": {
        "Easy": [
            "Pitch a smart water bottle to a busy college student in 60 seconds.",
            "How do you handle a prospect who says they already have a vendor?",
        ],
        "Medium": [
            "A CFO says your SaaS tool is 30% over budget. How do you reframe the conversation?",
            "Describe how you run discovery questions without sounding like a script.",
        ],
        "Hard": [
            "Turn around a stalled enterprise deal after the champion leaves the company.",
            "Sell a high-churn productivity platform to a skeptical VP of Engineering.",
        ],
    },
    "Public Speaking": {
        "Easy": [
            "Why every student should learn one non-technical skill before graduating.",
            "The best piece of advice you have ever ignored.",
        ],
        "Medium": [
            "Why boredom is becoming a rare and valuable mental state.",
            "How to disagree respectfully in a room full of strong opinions.",
        ],
        "Hard": [
            "Argue that convenience is quietly eroding human resilience.",
            "Deliver a closing keynote on why failure only teaches if you audit the system.",
        ],
    },
}


class EvaluateRequest(BaseModel):
    field: str
    difficulty: str
    topic: str
    transcript: str
    telemetry: dict[str, Any]
    tone: str = "interview"


class RewriteRequest(BaseModel):
    field: str
    difficulty: str
    topic: str
    transcript: str
    tone: str = "interview"


class TTSRequest(BaseModel):
    text: str
    voice: str = "en-US-AriaNeural"


@app.get("/")
def serve_home():
    return FileResponse("static/index.html")


@app.get("/tones")
def get_tones():
    return {"tones": TONE_OPTIONS}


@app.get("/topic")
def get_topic(field: str = "Tech Interview", difficulty: str = "Medium"):
    field_bank = TOPIC_BANK.get(field) or TOPIC_BANK["Tech Interview"]
    pool = field_bank.get(difficulty) or field_bank["Medium"]
    return {
        "field": field,
        "difficulty": difficulty,
        "topic": random.choice(pool),
    }


@app.post("/transcribe")
async def transcribe(
    audio: UploadFile = File(...),
    duration_sec: float = Form(0.0),
):
    raw_bytes = await audio.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording received.")

    try:
        whisper_payload = transcribe_audio_groq(
            file_bytes=raw_bytes,
            filename=audio.filename or "recording.webm",
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Transcription failed: {exc}") from exc

    metrics = analyze_speech_telemetry(whisper_payload, recorded_seconds=duration_sec)
    return {
        "transcript": metrics["transcript"],
        "telemetry": metrics,
    }


@app.post("/evaluate")
def evaluate(payload: EvaluateRequest):
    transcript = (payload.transcript or "").strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="Transcript cannot be empty.")

    initial_state = {
        "field": payload.field,
        "difficulty": payload.difficulty,
        "topic": payload.topic,
        "transcript": transcript,
        "telemetry": payload.telemetry or {},
        "tone": payload.tone or "interview",
        "grammar_eval": {},
        "articulation_eval": {},
        "content_eval": {},
        "vocabulary_eval": {},
        "final_report": {},
    }

    try:
        result = EVAL_GRAPH.invoke(initial_state)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Evaluation graph failed: {exc}") from exc

    return result["final_report"]


@app.post("/rewrite")
def rewrite(payload: RewriteRequest):
    transcript = (payload.transcript or "").strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="Transcript cannot be empty.")

    try:
        rewritten = rewrite_speech_in_tone(
            field=payload.field,
            difficulty=payload.difficulty,
            topic=payload.topic,
            transcript=transcript,
            tone=payload.tone,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Rewrite failed: {exc}") from exc

    return {"tone": payload.tone, "improved_speech": rewritten}


@app.post("/tts")
async def text_to_speech(payload: TTSRequest):
    clean_text = (payload.text or "").strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    buffer = io.BytesIO()
    try:
        communicate = edge_tts.Communicate(text=clean_text[:2500], voice=payload.voice)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buffer.write(chunk["data"])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"TTS failed: {exc}") from exc

    buffer.seek(0)
    return StreamingResponse(buffer, media_type="audio/mpeg")