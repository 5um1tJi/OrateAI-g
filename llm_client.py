import os
import time
from dotenv import load_dotenv
from groq import Groq
from google import genai

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

GROQ_MODELS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]
GEMINI_MODEL = "gemini-2.5-flash"


def transcribe_audio_groq(file_bytes: bytes, filename: str = "recording.webm") -> dict:
    """Transcribe audio with Groq Whisper and return verbose_json with word timestamps."""
    if not groq_client:
        raise RuntimeError("GROQ_API_KEY is missing in .env")

    response = groq_client.audio.transcriptions.create(
        file=(filename, file_bytes),
        model="whisper-large-v3-turbo",
        response_format="verbose_json",
        timestamp_granularities=["word"],
    )
    # Convert SDK object to plain dict safely
    if hasattr(response, "model_dump"):
        return response.model_dump()
    return dict(response)


def generate_text_with_fallback(system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
    """Try Groq models with short backoff, then fall back to Gemini free API."""
    last_error = None

    if groq_client:
        for model_name in GROQ_MODELS:
            for attempt in range(2):
                try:
                    completion = groq_client.chat.completions.create(
                        model=model_name,
                        temperature=temperature,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    )
                    content = completion.choices[0].message.content
                    if content and content.strip():
                        return content.strip()
                except Exception as exc:
                    last_error = exc
                    time.sleep(1.2 * (attempt + 1))

    if gemini_client:
        try:
            combined_prompt = f"{system_prompt}\n\n{user_prompt}"
            res = gemini_client.models.generate_content(
                model=GEMINI_MODEL,
                contents=combined_prompt,
            )
            if res and getattr(res, "text", None):
                return res.text.strip()
        except Exception as exc:
            last_error = exc

    raise RuntimeError(f"Both Groq and Gemini failed. Last error: {last_error}")