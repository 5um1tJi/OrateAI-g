import re
from typing import Any

FILLER_WORDS = {
    "um",
    "uh",
    "erm",
    "ah",
    "like",
    "basically",
    "actually",
    "literally",
    "right",
}

FILLER_PHRASES = [
    "you know",
    "sort of",
    "kind of",
    "i mean",
]


def _normalize_word(token: str) -> str:
    return re.sub(r"[^a-z0-9']", "", token.lower().strip())


def analyze_speech_telemetry(whisper_payload: dict[str, Any], recorded_seconds: float) -> dict[str, Any]:
    """Compute instant WPM, filler counts, pause metrics, and repeated words from Whisper output."""
    transcript = (whisper_payload.get("text") or "").strip()
    words_raw = whisper_payload.get("words") or []

    cleaned_words: list[dict[str, Any]] = []
    for item in words_raw:
        raw_text = (item.get("word") or "").strip()
        norm = _normalize_word(raw_text)
        if not norm:
            continue
        start = float(item.get("start", 0.0) or 0.0)
        end = float(item.get("end", start) or start)
        cleaned_words.append({"word": norm, "raw": raw_text, "start": start, "end": end})

    total_words = len(cleaned_words)
    if total_words == 0 and transcript:
        fallback_tokens = [_normalize_word(w) for w in transcript.split()]
        total_words = len([w for w in fallback_tokens if w])

    # Duration calculation: prefer recorded_seconds if valid, else Whisper duration
    duration_sec = float(recorded_seconds or 0.0)
    if duration_sec <= 0.5:
        duration_sec = float(whisper_payload.get("duration") or 0.0)
    if duration_sec <= 0.5 and cleaned_words:
        duration_sec = max(1.0, cleaned_words[-1]["end"] - cleaned_words[0]["start"])

    minutes = max(duration_sec / 60.0, 1.0 / 60.0)
    wpm = round(total_words / minutes, 1) if total_words > 0 else 0.0

    if wpm == 0:
        pace_rating = "No Speech"
    elif wpm < 95:
        pace_rating = "Too Slow"
    elif wpm <= 155:
        pace_rating = "Natural / Ideal"
    elif wpm <= 180:
        pace_rating = "Slightly Fast"
    else:
        pace_rating = "Rushed"

    # Filler word & phrase detection
    filler_hits: list[dict[str, Any]] = []
    filler_breakdown: dict[str, int] = {}

    for idx, entry in enumerate(cleaned_words):
        w = entry["word"]
        if w in FILLER_WORDS:
            filler_breakdown[w] = filler_breakdown.get(w, 0) + 1
            filler_hits.append({"term": w, "at_sec": round(entry["start"], 2)})

        if idx + 1 < len(cleaned_words):
            bigram = f"{w} {cleaned_words[idx + 1]['word']}"
            if bigram in FILLER_PHRASES:
                filler_breakdown[bigram] = filler_breakdown.get(bigram, 0) + 1
                filler_hits.append({"term": bigram, "at_sec": round(entry["start"], 2)})

    total_fillers = sum(filler_breakdown.values())

    # Pause & stall analysis between consecutive words
    pauses: list[float] = []
    long_pauses: list[dict[str, Any]] = []

    for i in range(1, len(cleaned_words)):
        gap = cleaned_words[i]["start"] - cleaned_words[i - 1]["end"]
        if gap > 0.15:
            pauses.append(gap)
        if gap >= 1.5:
            long_pauses.append({
                "after_word": cleaned_words[i - 1]["raw"],
                "before_word": cleaned_words[i]["raw"],
                "gap_sec": round(gap, 2),
                "at_sec": round(cleaned_words[i - 1]["end"], 2),
            })

    max_pause_sec = round(max(pauses), 2) if pauses else 0.0
    avg_pause_sec = round(sum(pauses) / len(pauses), 2) if pauses else 0.0

    # Immediate back-to-back repeated words (e.g., "I I")
    repeated_words: list[str] = []
    for i in range(1, len(cleaned_words)):
        prev_w = cleaned_words[i - 1]["word"]
        curr_w = cleaned_words[i]["word"]
        if prev_w == curr_w and len(curr_w) > 1:
            repeated_words.append(curr_w)

    return {
        "transcript": transcript,
        "duration_sec": round(duration_sec, 1),
        "total_words": total_words,
        "wpm": wpm,
        "pace_rating": pace_rating,
        "total_fillers": total_fillers,
        "filler_breakdown": filler_breakdown,
        "filler_hits": filler_hits[:30],
        "max_pause_sec": max_pause_sec,
        "avg_pause_sec": avg_pause_sec,
        "long_pauses_count": len(long_pauses),
        "long_pauses": long_pauses[:15],
        "repeated_words_count": len(repeated_words),
        "repeated_words": repeated_words[:15],
    }