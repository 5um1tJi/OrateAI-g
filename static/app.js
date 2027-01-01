const state = {
  topic: "",
  mediaRecorder: null,
  chunks: [],
  countdownId: null,
  remainingSec: 60,
  recordedSec: 0,
  recordStartMs: 0,
  telemetry: null,
  transcript: "",
  report: null,
};

const el = {
  fieldSelect: document.getElementById("fieldSelect"),
  difficultySelect: document.getElementById("difficultySelect"),
  durationSelect: document.getElementById("durationSelect"),
  newTopicBtn: document.getElementById("newTopicBtn"),
  topicText: document.getElementById("topicText"),
  timerDisplay: document.getElementById("timerDisplay"),
  recordBtn: document.getElementById("recordBtn"),
  stopBtn: document.getElementById("stopBtn"),
  statusBanner: document.getElementById("statusBanner"),
  telemetrySection: document.getElementById("telemetrySection"),
  evaluateBtn: document.getElementById("evaluateBtn"),
  mWpm: document.getElementById("mWpm"),
  mPace: document.getElementById("mPace"),
  mFillers: document.getElementById("mFillers"),
  mMaxPause: document.getElementById("mMaxPause"),
  mRepeats: document.getElementById("mRepeats"),
  mWords: document.getElementById("mWords"),
  transcriptText: document.getElementById("transcriptText"),
  reportSection: document.getElementById("reportSection"),
  reportMeta: document.getElementById("reportMeta"),
  reportTopic: document.getElementById("reportTopic"),
  overallScore: document.getElementById("overallScore"),
  scoreGrammar: document.getElementById("scoreGrammar"),
  scoreArticulation: document.getElementById("scoreArticulation"),
  scoreContent: document.getElementById("scoreContent"),
  scoreVocabulary: document.getElementById("scoreVocabulary"),
  summaryGrammar: document.getElementById("summaryGrammar"),
  summaryArticulation: document.getElementById("summaryArticulation"),
  summaryContent: document.getElementById("summaryContent"),
  summaryVocabulary: document.getElementById("summaryVocabulary"),
  diffsContainer: document.getElementById("diffsContainer"),
  toneSelect: document.getElementById("toneSelect"),
  rewriteBtn: document.getElementById("rewriteBtn"),
  readAloudBtn: document.getElementById("readAloudBtn"),
  improvedSpeechText: document.getElementById("improvedSpeechText"),
  ttsAudio: document.getElementById("ttsAudio"),
  reportOriginalText: document.getElementById("reportOriginalText"),
  printBtn: document.getElementById("printBtn"),
};

function formatClock(seconds) {
  const safe = Math.max(0, Math.floor(seconds));
  const mins = String(Math.floor(safe / 60)).padStart(2, "0");
  const secs = String(safe % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

function setStatus(msg) {
  el.statusBanner.textContent = msg;
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function highlightFillers(transcript, breakdown) {
  let safe = escapeHtml(transcript);
  const terms = Object.keys(breakdown || {}).sort((a, b) => b.length - a.length);
  for (const term of terms) {
    const escapedTerm = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const regex = new RegExp(`\\b${escapedTerm}\\b`, "gi");
    safe = safe.replace(regex, (match) => `<span class="filler-pill">${match}</span>`);
  }
  return safe;
}

async function fetchTopic() {
  const field = el.fieldSelect.value;
  const difficulty = el.difficultySelect.value;
  setStatus("Fetching random topic...");
  const res = await fetch(`/topic?field=${encodeURIComponent(field)}&difficulty=${encodeURIComponent(difficulty)}`);
  const data = await res.json();
  state.topic = data.topic;
  el.topicText.textContent = data.topic;
  setStatus(`Topic loaded (${field} • ${difficulty}). Press Start Recording when ready.`);
}

function resetTimerDisplay() {
  const dur = Number(el.durationSelect.value || 60);
  state.remainingSec = dur;
  el.timerDisplay.textContent = formatClock(dur);
}

async function startRecording() {
  if (!state.topic) {
    await fetchTopic();
  }

  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    setStatus(`Microphone access denied or unavailable: ${err.message}`);
    return;
  }

  state.chunks = [];
  const recorder = new MediaRecorder(stream);
  state.mediaRecorder = recorder;
  state.recordStartMs = Date.now();
  resetTimerDisplay();

  recorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) {
      state.chunks.push(event.data);
    }
  };

  recorder.onstop = async () => {
    clearInterval(state.countdownId);
    stream.getTracks().forEach((track) => track.stop());
    el.recordBtn.disabled = false;
    el.stopBtn.disabled = true;

    const elapsed = Math.max(1, (Date.now() - state.recordStartMs) / 1000);
    state.recordedSec = Number(elapsed.toFixed(1));

    const blob = new Blob(state.chunks, { type: recorder.mimeType || "audio/webm" });
    await uploadAndTranscribe(blob, state.recordedSec);
  };

  recorder.start();
  el.recordBtn.disabled = true;
  el.stopBtn.disabled = false;
  setStatus("Recording... Speak clearly. Recording will auto-stop when time hits 00:00.");

  state.countdownId = setInterval(() => {
    state.remainingSec -= 1;
    el.timerDisplay.textContent = formatClock(state.remainingSec);
    if (state.remainingSec <= 0) {
      stopRecording();
    }
  }, 1000);
}

function stopRecording() {
  if (state.mediaRecorder && state.mediaRecorder.state !== "inactive") {
    state.mediaRecorder.stop();
  }
}

async function uploadAndTranscribe(blob, durationSec) {
  setStatus("Transcribing audio & computing instant WPM, fillers, and pauses...");
  const formData = new FormData();
  formData.append("audio", blob, "recording.webm");
  formData.append("duration_sec", String(durationSec));

  try {
    const res = await fetch("/transcribe", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Transcription error");
    }

    state.transcript = data.transcript || "";
    state.telemetry = data.telemetry || {};

    el.mWpm.textContent = state.telemetry.wpm ?? 0;
    el.mPace.textContent = state.telemetry.pace_rating ?? "-";
    el.mFillers.textContent = state.telemetry.total_fillers ?? 0;
    el.mMaxPause.textContent = `${state.telemetry.max_pause_sec ?? 0}s`;
    el.mRepeats.textContent = state.telemetry.repeated_words_count ?? 0;
    el.mWords.textContent = state.telemetry.total_words ?? 0;

    el.transcriptText.innerHTML = highlightFillers(
      state.transcript,
      state.telemetry.filler_breakdown
    );

    el.telemetrySection.classList.remove("hidden");
    setStatus("Transcription complete! Click 'Evaluate Speech (Parallel LangGraph)' for full coaching.");
  } catch (err) {
    setStatus(`Transcription failed: ${err.message}`);
  }
}

async function evaluateSpeech() {
  if (!state.transcript) return;
  el.evaluateBtn.disabled = true;
  setStatus("Running 4 parallel LangGraph evaluation nodes (Grammar, Articulation, Content, Vocabulary)...");

  try {
    const res = await fetch("/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        field: el.fieldSelect.value,
        difficulty: el.difficultySelect.value,
        topic: state.topic,
        transcript: state.transcript,
        telemetry: state.telemetry || {},
        tone: el.toneSelect.value,
      }),
    });
    const report = await res.json();
    if (!res.ok) {
      throw new Error(report.detail || "Evaluation failed");
    }

    state.report = report;
    renderReport(report);
    setStatus("Evaluation complete! Your full report and printable sheet are ready below.");
  } catch (err) {
    setStatus(`Evaluation failed: ${err.message}`);
  } finally {
    el.evaluateBtn.disabled = false;
  }
}

function renderReport(report) {
  el.reportMeta.textContent = `${el.fieldSelect.value} • ${el.difficultySelect.value} • Tone: ${report.tone}`;
  el.reportTopic.textContent = state.topic;
  el.overallScore.textContent = `${report.overall_score}/100`;

  el.scoreGrammar.textContent = report.scores?.grammar ?? "-";
  el.scoreArticulation.textContent = report.scores?.articulation ?? "-";
  el.scoreContent.textContent = report.scores?.content ?? "-";
  el.scoreVocabulary.textContent = report.scores?.vocabulary ?? "-";

  el.summaryGrammar.textContent = report.grammar?.summary || "";
  el.summaryArticulation.textContent = report.articulation?.summary || "";
  el.summaryContent.textContent = report.content?.summary || "";
  el.summaryVocabulary.textContent = report.vocabulary?.summary || "";

  const diffs = report.grammar?.diffs || [];
  if (!diffs.length) {
    el.diffsContainer.innerHTML = `<div class="text-sm text-slate-400">No sentence-level diffs returned; check the AI-improved rewrite below.</div>`;
  } else {
    el.diffsContainer.innerHTML = diffs
      .map(
        (d) => `
        <div class="diff-row">
          <div>
            <div class="text-xs uppercase text-rose-400 font-semibold mb-1">Original</div>
            <p class="text-sm text-slate-200">${escapeHtml(d.original)}</p>
          </div>
          <div>
            <div class="text-xs uppercase text-emerald-400 font-semibold mb-1">Improved (${escapeHtml(d.tag || "Grammar")})</div>
            <p class="text-sm text-emerald-200">${escapeHtml(d.corrected)}</p>
            <p class="text-xs text-slate-400 mt-1">${escapeHtml(d.reason || "")}</p>
          </div>
        </div>`
      )
      .join("");
  }

  el.improvedSpeechText.textContent = report.improved_speech || "";
  el.reportOriginalText.textContent = state.transcript;
  el.reportSection.classList.remove("hidden");
  el.printBtn.disabled = false;
}

async function updateToneRewrite() {
  if (!state.transcript) return;
  el.rewriteBtn.disabled = true;
  setStatus(`Rewriting speech in '${el.toneSelect.value}' tone...`);

  try {
    const res = await fetch("/rewrite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        field: el.fieldSelect.value,
        difficulty: el.difficultySelect.value,
        topic: state.topic,
        transcript: state.transcript,
        tone: el.toneSelect.value,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Rewrite failed");

    el.improvedSpeechText.textContent = data.improved_speech || "";
    setStatus(`Tone updated to ${data.tone}.`);
  } catch (err) {
    setStatus(`Rewrite failed: ${err.message}`);
  } finally {
    el.rewriteBtn.disabled = false;
  }
}

async function readAloud() {
  const text = (el.improvedSpeechText.textContent || "").trim();
  if (!text) return;

  el.readAloudBtn.disabled = true;
  setStatus("Generating natural voice playback...");

  try {
    const res = await fetch("/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, voice: "en-US-AriaNeural" }),
    });
    if (!res.ok) throw new Error("Backend TTS unavailable");

    const audioBlob = await res.blob();
    const url = URL.createObjectURL(audioBlob);
    el.ttsAudio.src = url;
    el.ttsAudio.classList.remove("hidden");
    await el.ttsAudio.play();
    setStatus("Playing AI-improved speech.");
  } catch {
    // Fallback to zero-cost browser speech synthesis
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      window.speechSynthesis.speak(utter);
      setStatus("Playing via browser voice fallback.");
    } else {
      setStatus("Read-aloud is not supported in this browser.");
    }
  } finally {
    el.readAloudBtn.disabled = false;
  }
}

el.newTopicBtn.addEventListener("click", fetchTopic);
el.durationSelect.addEventListener("change", resetTimerDisplay);
el.recordBtn.addEventListener("click", startRecording);
el.stopBtn.addEventListener("click", stopRecording);
el.evaluateBtn.addEventListener("click", evaluateSpeech);
el.rewriteBtn.addEventListener("click", updateToneRewrite);
el.readAloudBtn.addEventListener("click", readAloud);

resetTimerDisplay();
fetchTopic();