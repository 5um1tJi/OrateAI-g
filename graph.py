import json
import re
from typing import Any, TypedDict
from langgraph.graph import END, START, StateGraph

from llm_client import generate_text_with_fallback

TONE_OPTIONS = {
    "natural": "Natural & Fluent (clear everyday speech, warm and confident)",
    "interview": "Interview-Sharp (concise, structured, action-oriented, zero fluff)",
    "formal": "Formal / Essay-Grade (polished academic or UPSC-ready articulation)",
    "persuasive": "Persuasive / Sales (compelling hook, value-driven, high conviction)",
}


class SpeechEvalState(TypedDict):
    field: str
    difficulty: str
    topic: str
    transcript: str
    telemetry: dict[str, Any]
    tone: str
    grammar_eval: dict[str, Any]
    articulation_eval: dict[str, Any]
    content_eval: dict[str, Any]
    vocabulary_eval: dict[str, Any]
    final_report: dict[str, Any]


def _parse_json_loose(raw_text: str, fallback: dict[str, Any]) -> dict[str, Any]:
    """Safely parse JSON even if the model wraps it in ```json fences or extra text."""
    text = (raw_text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    return fallback


def grammar_node(state: SpeechEvalState) -> dict[str, Any]:
    system_prompt = (
        "You are an English grammar coach. Return ONLY valid JSON with keys: "
        'score (0-100 int), summary (string), diffs (list of objects with keys original, corrected, reason, tag).'
    )
    user_prompt = (
        f"Field: {state['field']} | Difficulty: {state['difficulty']} | Topic: {state['topic']}\n"
        f"Transcript:\n{state['transcript']}\n\n"
        "Extract 2 to 6 concrete side-by-side improvements showing what was said vs. grammatically correct phrasing."
    )
    fallback = {
        "score": 75,
        "summary": "Core meaning came through; tighten verb tenses and article usage.",
        "diffs": [],
    }
    raw = generate_text_with_fallback(system_prompt, user_prompt, temperature=0.2)
    return {"grammar_eval": _parse_json_loose(raw, fallback)}


def articulation_node(state: SpeechEvalState) -> dict[str, Any]:
    t = state["telemetry"]
    system_prompt = (
        "You are a speech articulation and delivery coach. Return ONLY valid JSON with keys: "
        "score (0-100 int), summary (string), hedging_phrases (list of strings), delivery_tips (list of strings)."
    )
    user_prompt = (
        f"WPM: {t.get('wpm')} ({t.get('pace_rating')}), Fillers: {t.get('total_fillers')}, "
        f"Max Pause: {t.get('max_pause_sec')}s, Repeated Words: {t.get('repeated_words_count')}\n"
        f"Transcript:\n{state['transcript']}\n\n"
        "Evaluate articulation, clarity, hesitation/hedging, and how to recover smoothly from pauses."
    )
    fallback = {
        "score": 74,
        "summary": "Review pause recovery and trim filler words before key nouns.",
        "hedging_phrases": [],
        "delivery_tips": ["Pause briefly after a period rather than mid-clause."],
    }
    raw = generate_text_with_fallback(system_prompt, user_prompt, temperature=0.25)
    return {"articulation_eval": _parse_json_loose(raw, fallback)}


def content_node(state: SpeechEvalState) -> dict[str, Any]:
    system_prompt = (
        "You are an evaluation rubric specialist. Return ONLY valid JSON with keys: "
        "score (0-100 int), summary (string), strengths (list of strings), missing_angles (list of strings)."
    )
    user_prompt = (
        f"Field: {state['field']} | Difficulty: {state['difficulty']} | Topic: {state['topic']}\n"
        f"Transcript:\n{state['transcript']}\n\n"
        "Score relevance, depth for the selected difficulty, opening hook, structure, and conclusion."
    )
    fallback = {
        "score": 76,
        "summary": "Add a sharper thesis statement up front and a 1-sentence takeaway at the end.",
        "strengths": ["Attempted the prompt directly."],
        "missing_angles": ["Concrete example or counter-perspective."],
    }
    raw = generate_text_with_fallback(system_prompt, user_prompt, temperature=0.25)
    return {"content_eval": _parse_json_loose(raw, fallback)}


def vocabulary_node(state: SpeechEvalState) -> dict[str, Any]:
    system_prompt = (
        "You are a lexical coach. Return ONLY valid JSON with keys: "
        "score (0-100 int), summary (string), upgrades (list of objects with weak_word, better_options, example)."
    )
    user_prompt = (
        f"Field: {state['field']} | Topic: {state['topic']}\n"
        f"Transcript:\n{state['transcript']}\n\n"
        "Identify weak, vague, or repetitive words and suggest stronger field-appropriate alternatives."
    )
    fallback = {
        "score": 75,
        "summary": "Replace generic verbs with domain-specific action words.",
        "upgrades": [],
    }
    raw = generate_text_with_fallback(system_prompt, user_prompt, temperature=0.3)
    return {"vocabulary_eval": _parse_json_loose(raw, fallback)}


def rewrite_speech_in_tone(
    field: str,
    difficulty: str,
    topic: str,
    transcript: str,
    tone: str,
) -> str:
    """Generate or switch the AI-improved speech rewrite for a specific tone."""
    tone_key = tone if tone in TONE_OPTIONS else "interview"
    tone_desc = TONE_OPTIONS[tone_key]
    system_prompt = (
        "You rewrite spoken transcripts into polished, natural, speakable English. "
        "Preserve the speaker's core ideas without inventing fake facts. Return ONLY the rewritten speech text."
    )
    user_prompt = (
        f"Field: {field}\n"
        f"Difficulty: {difficulty}\n"
        f"Topic: {topic}\n"
        f"Target Tone: {tone_desc}\n\n"
        f"Original Transcript:\n{transcript}"
    )
    return generate_text_with_fallback(system_prompt, user_prompt, temperature=0.4)


def aggregator_node(state: SpeechEvalState) -> dict[str, Any]:
    g = state["grammar_eval"]
    a = state["articulation_eval"]
    c = state["content_eval"]
    v = state["vocabulary_eval"]

    scores = [
        int(g.get("score", 75) or 75),
        int(a.get("score", 75) or 75),
        int(c.get("score", 75) or 75),
        int(v.get("score", 75) or 75),
    ]
    overall_score = round(sum(scores) / len(scores))

    tone_key = state.get("tone") or "interview"
    improved_speech = rewrite_speech_in_tone(
        field=state["field"],
        difficulty=state["difficulty"],
        topic=state["topic"],
        transcript=state["transcript"],
        tone=tone_key,
    )

    report = {
        "overall_score": overall_score,
        "tone": tone_key,
        "improved_speech": improved_speech,
        "scores": {
            "grammar": scores[0],
            "articulation": scores[1],
            "content": scores[2],
            "vocabulary": scores[3],
        },
        "grammar": g,
        "articulation": a,
        "content": c,
        "vocabulary": v,
        "action_suggestions": [
            g.get("summary", ""),
            a.get("summary", ""),
            c.get("summary", ""),
            v.get("summary", ""),
        ],
    }
    return {"final_report": report}


def build_eval_graph():
    builder = StateGraph(SpeechEvalState)

    builder.add_node("grammar_node", grammar_node)
    builder.add_node("articulation_node", articulation_node)
    builder.add_node("content_node", content_node)
    builder.add_node("vocabulary_node", vocabulary_node)
    builder.add_node("aggregator_node", aggregator_node)

    # Parallel fan-out from START
    builder.add_edge(START, "grammar_node")
    builder.add_edge(START, "articulation_node")
    builder.add_edge(START, "content_node")
    builder.add_edge(START, "vocabulary_node")

    # Fan-in to aggregator
    builder.add_edge("grammar_node", "aggregator_node")
    builder.add_edge("articulation_node", "aggregator_node")
    builder.add_edge("content_node", "aggregator_node")
    builder.add_edge("vocabulary_node", "aggregator_node")

    builder.add_edge("aggregator_node", END)
    return builder.compile()


EVAL_GRAPH = build_eval_graph()