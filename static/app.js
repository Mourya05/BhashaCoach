const LANGUAGES = [
  { id: "hinglish", name: "Hinglish", ex: "Dekho, simple rule hai..." },
  { id: "tenglish", name: "Tenglish", ex: "Choodu, simple rule enti ante..." },
  { id: "tanglish", name: "Tanglish", ex: "Paaru, simple rule enna na..." },
  { id: "marathi", name: "Marathi", ex: "Bagh, simple rule ahe..." },
  { id: "english", name: "English", ex: "Look, here is a simple rule..." },
];

const GOALS = [
  { id: "tenses", label: "Spoken English / Tenses" },
  { id: "interview_intro", label: "Interview Prep" },
  { id: "excel_basics", label: "Excel Basics" },
];

const LOCALIZED_UI = {
  hinglish: {
    welcomeTitle: "Namaste! Main BhashaCoach hoon.",
    welcomeDesc: "Roz 2 minute practice karo — Tenses, Interview Intro, ya Excel basics.",
    placeholder: "Hinglish ya English mein likho...",
    chips: [
      { label: "Tenses seekho", msg: "Sir mujhe tense samajh nahi aa raha" },
      { label: "Interview Intro", msg: "Kal interview hai, self intro sikhao" },
      { label: "Excel Basics", msg: "Excel mein SUM aur VLOOKUP batao" },
      { label: "3Q Quiz lo", msg: "Ready hoon, tenses ka quiz lo" },
    ],
  },
  tenglish: {
    welcomeTitle: "Namaskaram! Nenu BhashaCoach ni.",
    welcomeDesc: "Daily 2 minutes practice cheddam — Tenses, Interview Intro, leda Excel.",
    placeholder: "Tenglish leda English lo type cheyyi...",
    chips: [
      { label: "Tenses nerchuko", msg: "Sir naku tenses artham kavadam ledu" },
      { label: "Interview Intro", msg: "Repu interview undi, self intro cheppandi" },
      { label: "Excel Basics", msg: "Excel lo SUM mariyu VLOOKUP cheppandi" },
      { label: "3Q Quiz", msg: "Ready unnanu, tenses quiz ivvandi" },
    ],
  },
  tanglish: {
    welcomeTitle: "Vanakkam! Naan BhashaCoach.",
    welcomeDesc: "Daily 2 mins practice pannalam — Tenses, Interview Intro, illa Excel.",
    placeholder: "Tanglish illa English la type pannu...",
    chips: [
      { label: "Tenses kathukko", msg: "Sir enaku tenses puriyala" },
      { label: "Interview Intro", msg: "Naalaiku interview iruku, self intro sollunga" },
      { label: "Excel Basics", msg: "Excel la SUM and VLOOKUP sollunga" },
      { label: "3Q Quiz", msg: "Ready-a iruken, tenses quiz kudunga" },
    ],
  },
  marathi: {
    welcomeTitle: "Namaskar! Mi BhashaCoach ahe.",
    welcomeDesc: "Roj 2 minute practice kara — Tenses, Interview Intro, ki Excel.",
    placeholder: "Marathi ki English madhe liha...",
    chips: [
      { label: "Tenses shika", msg: "Sir mala tenses samjat nahit" },
      { label: "Interview Intro", msg: "Udya interview ahe, self intro shikva" },
      { label: "Excel Basics", msg: "Excel madhe SUM ani VLOOKUP sanga" },
      { label: "3Q Quiz", msg: "Ready ahe, tenses quiz ghya" },
    ],
  },
  english: {
    welcomeTitle: "Hello! I am BhashaCoach.",
    welcomeDesc: "Practice 2 minutes a day — Tenses, Interview Intro, or Excel basics.",
    placeholder: "Type your message in English...",
    chips: [
      { label: "Learn Tenses", msg: "I want to learn English tenses" },
      { label: "Interview Intro", msg: "Help me prepare my interview self intro" },
      { label: "Excel Basics", msg: "Teach me SUM and VLOOKUP in Excel" },
      { label: "Take 3Q Quiz", msg: "I am ready for a tenses quiz" },
    ],
  },
};

const TTS_LOCALE_MAP = {
  hinglish: ["hi-IN", "en-IN", "en-US"],
  tenglish: ["te-IN", "en-IN", "en-US"],
  tanglish: ["ta-IN", "en-IN", "en-US"],
  marathi: ["mr-IN", "en-IN", "en-US"],
  english: ["en-IN", "en-GB", "en-US"],
};

const state = {
  token: localStorage.getItem("bc_token") || "",
  userId: localStorage.getItem("bc_user_id") || "",
  profile: null,
  unresolvedMistakes: [],
  resolvedMistakes: [],
  stats: {},
  history: [],
  authMode: "signin",
  signupLang: "hinglish",
  signupGoal: "interview_intro",
  mistakeFilter: "active",
  telemetryOn: localStorage.getItem("bc_telemetry") === "true",
  autoVoice: localStorage.getItem("bc_auto_voice") === "true",
  voiceRate: parseFloat(localStorage.getItem("bc_voice_rate") || "1.0"),
  isBusy: false,
  voiceModeOpen: false,
  voiceState: "idle", // idle | listening | thinking | speaking
  voices: [],
};

let quickRecorder = null;
let quickChunks = [];
let quickRecording = false;

let callRecorder = null;
let callChunks = [];

// Init
document.addEventListener("DOMContentLoaded", () => {
  initVoices();
  renderOnboardingSelectors();
  syncSettingsControls();

  if (state.token && state.userId) {
    loadProfile();
  } else {
    showAuthOverlay();
  }
});

function initVoices() {
  if (!("speechSynthesis" in window)) return;
  const load = () => {
    state.voices = window.speechSynthesis.getVoices() || [];
  };
  load();
  if (window.speechSynthesis.onvoiceschanged !== undefined) {
    window.speechSynthesis.onvoiceschanged = load;
  }
}

// Safe HTML escaping + lightweight markdown
function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderSafeMarkdown(rawText) {
  let safe = escapeHtml(rawText);
  safe = safe.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  safe = safe.replace(/\*(.+?)\*/g, "<em>$1</em>");
  safe = safe.replace(/`([^`]+)`/g, "<code>$1</code>");
  safe = safe.replace(/\n/g, "<br>");
  return safe;
}

function stripMarkdownForSpeech(text) {
  return String(text || "")
    .replace(/[*_`#>-]/g, " ")
    .replace(/[\u{1F300}-\u{1FAFF}]/gu, "")
    .replace(/\s+/g, " ")
    .trim();
}

function showToast(message, type = "success") {
  const container = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3000);
}

// Auth & Onboarding
function showAuthOverlay() {
  document.getElementById("authOverlay").classList.remove("hidden");
}

function hideAuthOverlay() {
  document.getElementById("authOverlay").classList.add("hidden");
}

function setAuthMode(mode) {
  state.authMode = mode;
  document.getElementById("tabSignIn").classList.toggle("active", mode === "signin");
  document.getElementById("tabSignUp").classList.toggle("active", mode === "signup");
  document.getElementById("signupFields").classList.toggle("hidden", mode === "signin");
  document.getElementById("authSubmitBtn").textContent = mode === "signin" ? "Sign In" : "Create Account & Start";
  document.getElementById("authError").classList.add("hidden");
}

function renderOnboardingSelectors() {
  const langGrid = document.getElementById("onboardingLangGrid");
  langGrid.innerHTML = LANGUAGES.map((l) => `
    <button type="button" class="lang-card ${state.signupLang === l.id ? "selected" : ""}" onclick="selectSignupLang('${l.id}')">
      <div class="lang-card-title">${escapeHtml(l.name)}</div>
      <div class="lang-card-ex">${escapeHtml(l.ex)}</div>
    </button>
  `).join("");

  const goalGrid = document.getElementById("onboardingGoalGrid");
  goalGrid.innerHTML = GOALS.map((g) => `
    <button type="button" class="goal-chip ${state.signupGoal === g.id ? "selected" : ""}" onclick="selectSignupGoal('${g.id}')">
      ${escapeHtml(g.label)}
    </button>
  `).join("");
}

function selectSignupLang(id) {
  state.signupLang = id;
  renderOnboardingSelectors();
}

function selectSignupGoal(id) {
  state.signupGoal = id;
  renderOnboardingSelectors();
}

async function handleAuthSubmit(e) {
  e.preventDefault();
  const errEl = document.getElementById("authError");
  errEl.classList.add("hidden");

  const user_id = document.getElementById("authUsername").value.trim();
  const pin = document.getElementById("authPin").value.trim();
  const name = document.getElementById("authName").value.trim();

  const btn = document.getElementById("authSubmitBtn");
  btn.disabled = true;

  try {
    const res = await fetch("/auth", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id,
        pin,
        name: state.authMode === "signup" ? name : "",
        language_pref: state.signupLang,
        goal: state.signupGoal,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Authentication failed");
    }

    state.token = data.token;
    state.userId = data.profile.user_id;
    localStorage.setItem("bc_token", state.token);
    localStorage.setItem("bc_user_id", state.userId);
    hideAuthOverlay();
    showToast(data.status === "registered" ? "Welcome to BhashaCoach!" : `Welcome back, ${data.profile.name}!`);
    await loadProfile();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
}

async function signOut() {
  try {
    if (state.token) {
      await fetch("/logout", {
        method: "POST",
        headers: { "X-Session-Token": state.token },
      });
    }
  } catch (_) {}
  stopSpeaking();
  localStorage.removeItem("bc_token");
  localStorage.removeItem("bc_user_id");
  state.token = "";
  state.userId = "";
  state.profile = null;
  state.history = [];
  showAuthOverlay();
  switchTab("coach");
}

// Profile & State Sync
async function loadProfile() {
  if (!state.userId) return;
  try {
    const res = await fetch(`/profile/${encodeURIComponent(state.userId)}`);
    if (!res.ok) throw new Error("Failed to load profile");
    const data = await res.json();
    state.profile = data.profile;
    state.unresolvedMistakes = data.unresolved_mistakes || [];
    state.resolvedMistakes = data.resolved_mistakes || [];
    state.stats = data.stats || {};
    state.history = data.recent_history || [];
    renderAll();
  } catch (err) {
    showToast("Could not load profile", "error");
  }
}

function renderAll() {
  if (!state.profile) return;
  const p = state.profile;
  const lp = p.level_progress || { rank: 1, xp_in_level: 0, progress_pct: 0, xp_to_next: 100 };
  const langObj = LANGUAGES.find((l) => l.id === p.language_pref) || LANGUAGES[0];

  // Top bar
  document.getElementById("langPillBtn").textContent = `${langObj.name} ▾`;
  document.getElementById("topStreak").textContent = `🔥 ${p.streak_days}d`;
  document.getElementById("topLevelXp").textContent = `Lvl ${lp.rank} • ${lp.xp_in_level}/100 XP`;
  document.getElementById("topXpFill").style.width = `${lp.progress_pct}%`;

  // Mistakes badge
  const badge = document.getElementById("mistakesNavBadge");
  const activeCount = state.unresolvedMistakes.length;
  badge.textContent = activeCount;
  badge.classList.toggle("hidden", activeCount === 0);

  // Coach UI
  renderQuickChips();
  renderChatHistory();

  // Mistakes UI
  renderMistakes();

  // Progress UI
  renderProgressTab();
}

function renderQuickChips() {
  const lang = state.profile?.language_pref || "hinglish";
  const cfg = LOCALIZED_UI[lang] || LOCALIZED_UI.hinglish;
  document.getElementById("msgInput").placeholder = cfg.placeholder;
  document.getElementById("voiceLangLabel").textContent = `${(LANGUAGES.find((l) => l.id === lang) || LANGUAGES[0]).name} Mode`;

  const container = document.getElementById("quickChips");
  container.innerHTML = cfg.chips.map((c) => `
    <button class="chip-btn" type="button" onclick="sendQuickPrompt(${escapeHtml(JSON.stringify(c.msg))})">
      ${escapeHtml(c.label)}
    </button>
  `).join("");
}

function renderChatHistory() {
  const scroll = document.getElementById("chatScroll");
  const lang = state.profile?.language_pref || "hinglish";
  const cfg = LOCALIZED_UI[lang] || LOCALIZED_UI.hinglish;

  if (!state.history.length) {
    scroll.innerHTML = `
      <div class="welcome-card">
        <h3>${escapeHtml(cfg.welcomeTitle)}</h3>
        <p>${escapeHtml(cfg.welcomeDesc)}</p>
        <div class="starter-grid">
          ${cfg.chips.slice(0, 3).map((c) => `
            <button class="starter-btn" type="button" onclick="sendQuickPrompt(${escapeHtml(JSON.stringify(c.msg))})">
              <strong>${escapeHtml(c.label)}</strong>
              <span>Start →</span>
            </button>
          `).join("")}
        </div>
      </div>
    `;
    return;
  }

  scroll.innerHTML = "";
  state.history.forEach((m) => {
    appendChatBubble(m.role, m.content, {
      latency_ms: m.latency_ms,
      cost_paise: m.cost_paise,
      tools_called: m.tool_used ? m.tool_used.split(",") : [],
      word_count: m.content ? m.content.trim().split(/\s+/).length : 0,
    }, false);
  });
  scroll.scrollTop = scroll.scrollHeight;
}

function appendChatBubble(role, text, meta = {}, scrollToBottom = true) {
  const scroll = document.getElementById("chatScroll");
  const welcome = scroll.querySelector(".welcome-card");
  if (welcome) welcome.remove();

  const row = document.createElement("div");
  row.className = `msg-row ${role === "user" ? "user" : "bot"}`;

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.innerHTML = renderSafeMarkdown(text);
  row.appendChild(bubble);

  if (role !== "user") {
    const actions = document.createElement("div");
    actions.className = "msg-actions";

    const replayBtn = document.createElement("button");
    replayBtn.className = "replay-btn";
    replayBtn.type = "button";
    replayBtn.textContent = "🔊 Replay";
    replayBtn.onclick = () => speakText(text);
    actions.appendChild(replayBtn);

    if (state.telemetryOn && meta.latency_ms !== undefined && meta.latency_ms !== null) {
      const tools = meta.tools_called?.length ? meta.tools_called.join(",") : "none";
      const guard = meta.guardrail_triggered ? ` | guard:${meta.guardrail_triggered}` : "";
      const tel = document.createElement("span");
      tel.className = "telemetry-line";
      tel.textContent = `${meta.latency_ms}ms | ${meta.cost_paise ?? 0}p | ${meta.word_count ?? 0}w | tools:${tools}${guard}`;
      actions.appendChild(tel);
    }

    row.appendChild(actions);
  }

  scroll.appendChild(row);
  if (scrollToBottom) {
    scroll.scrollTop = scroll.scrollHeight;
  }
}

function appendTypingIndicator() {
  const scroll = document.getElementById("chatScroll");
  const row = document.createElement("div");
  row.id = "typingIndicator";
  row.className = "msg-row bot";
  row.innerHTML = `<div class="msg-bubble"><div class="typing-dots"><span></span><span></span><span></span></div></div>`;
  scroll.appendChild(row);
  scroll.scrollTop = scroll.scrollHeight;
}

function removeTypingIndicator() {
  const el = document.getElementById("typingIndicator");
  if (el) el.remove();
}

function sendQuickPrompt(text) {
  document.getElementById("msgInput").value = text;
  sendChatMessage();
}

async function sendChatMessage(overrideText = null) {
  if (state.isBusy || !state.userId) return;
  const input = document.getElementById("msgInput");
  const text = (overrideText !== null ? overrideText : input.value).trim();
  if (!text) return;

  if (overrideText === null) input.value = "";
  state.isBusy = true;
  document.getElementById("sendBtn").disabled = true;

  appendChatBubble("user", text);
  state.history.push({ role: "user", content: text });
  appendTypingIndicator();

  try {
    const res = await fetch("/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(state.token ? { "X-Session-Token": state.token } : {}),
      },
      body: JSON.stringify({
        user_id: state.userId,
        message: text,
        prompt_version: "v3_optimized",
      }),
    });
    const data = await res.json();
    removeTypingIndicator();

    if (!res.ok) throw new Error(data.detail || "Chat error");

    state.history.push({
      role: "assistant",
      content: data.reply,
      latency_ms: data.latency_ms,
      cost_paise: data.cost_paise,
      tool_used: (data.tools_called || []).join(","),
    });

    appendChatBubble("assistant", data.reply, data);
    handleTurnFeedback(data);

    if (state.autoVoice && !state.voiceModeOpen) {
      speakText(data.reply);
    }
    await loadProfile();
  } catch (err) {
    removeTypingIndicator();
    appendChatBubble("assistant", "Network error. Please try again.");
  } finally {
    state.isBusy = false;
    document.getElementById("sendBtn").disabled = false;
    input.focus();
  }
}

function handleTurnFeedback(data) {
  const prevLevel = state.profile?.skill_level || 1;
  if (data.mistake_logged) {
    showToast("Saved to Mistake Notebook", "amber");
  }
  if (data.skill_level && data.skill_level > prevLevel) {
    showToast(`Level Up! Skill Level ${data.skill_level}/5 (+${data.xp_earned} XP)`, "success");
  } else if (data.xp_earned > 0) {
    showToast(`+${data.xp_earned} XP`, "success");
  }
}

// Quick Mic in Chat Bar
async function toggleQuickMic() {
  const micBtn = document.getElementById("micBtn");
  if (!quickRecording) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("Microphone not supported in this browser", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      quickRecorder = new MediaRecorder(stream);
      quickChunks = [];
      quickRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) quickChunks.push(e.data);
      };
      quickRecorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(quickChunks, { type: "audio/webm" });
        await uploadVoiceBlob(blob, false);
      };
      quickRecorder.start();
      quickRecording = true;
      micBtn.classList.add("recording");
    } catch (err) {
      showToast("Microphone permission denied", "error");
    }
  } else {
    quickRecorder.stop();
    quickRecording = false;
    micBtn.classList.remove("recording");
  }
}

async function uploadVoiceBlob(blob, isCallMode) {
  if (!blob || blob.size < 100) {
    showToast("Recording was empty. Try speaking closer to mic.", "amber");
    if (isCallMode) setVoiceOverlayState("idle", "Tap mic to speak", "Recording was too short");
    return;
  }

  const fd = new FormData();
  fd.append("user_id", state.userId);
  fd.append("language_pref", state.profile?.language_pref || "hinglish");
  fd.append("audio", blob, "voice.webm");

  if (!isCallMode) {
    appendChatBubble("user", "🎙️ Voice note sent...");
    appendTypingIndicator();
  } else {
    setVoiceOverlayState("thinking", "Thinking...", "Transcribing & preparing reply");
  }

  try {
    const res = await fetch("/voice", {
      method: "POST",
      headers: state.token ? { "X-Session-Token": state.token } : {},
      body: fd,
    });
    const data = await res.json();
    if (!isCallMode) removeTypingIndicator();

    if (!res.ok) {
      throw new Error(data.detail || "Voice processing failed");
    }

    const replyText = data.reply || "";
    if (!isCallMode) {
      const display = data.transcript ? `(Heard: "${data.transcript}")\n\n${replyText}` : replyText;
      appendChatBubble("assistant", display, data);
      if (state.autoVoice) speakText(replyText);
    } else {
      const tBox = document.getElementById("voiceTranscriptBox");
      const rBox = document.getElementById("voiceReplyBox");
      if (data.transcript) {
        document.getElementById("voiceTranscriptText").textContent = data.transcript;
        tBox.classList.remove("hidden");
      }
      document.getElementById("voiceReplyText").textContent = stripMarkdownForSpeech(replyText);
      rBox.classList.remove("hidden");

      speakText(replyText, {
        onStart: () => setVoiceOverlayState("speaking", "Speaking...", "Tap Stop Speaking to interrupt"),
        onEnd: () => setVoiceOverlayState("idle", "Tap mic to speak", "Your turn to reply"),
      });
    }

    handleTurnFeedback(data);
    await loadProfile();
  } catch (err) {
    if (!isCallMode) removeTypingIndicator();
    showToast(err.message, "error");
    if (isCallMode) setVoiceOverlayState("idle", "Tap mic to speak", err.message);
  }
}

// Conversational Voice Assistant Overlay
function openVoiceMode() {
  state.voiceModeOpen = true;
  stopSpeaking();
  document.getElementById("voiceOverlay").classList.remove("hidden");
  document.getElementById("voiceTranscriptBox").classList.add("hidden");
  document.getElementById("voiceReplyBox").classList.add("hidden");
  const ttsSupported = "speechSynthesis" in window;
  setVoiceOverlayState(
    "idle",
    "Tap mic to speak",
    ttsSupported ? "Speak naturally in your chosen language" : "Voice output unsupported in this browser; captions will show"
  );
}

function closeVoiceMode() {
  if (state.voiceState === "listening" && callRecorder) {
    callRecorder.stop();
  }
  stopSpeaking();
  state.voiceModeOpen = false;
  document.getElementById("voiceOverlay").classList.add("hidden");
}

function setVoiceOverlayState(newState, title, hint) {
  state.voiceState = newState;
  const orb = document.getElementById("voiceOrb");
  orb.className = `voice-orb state-${newState}`;

  const iconMap = { idle: "🎙️", listening: "⏹️", thinking: "⏳", speaking: "🔊" };
  document.getElementById("voiceOrbIcon").textContent = iconMap[newState] || "🎙️";
  document.getElementById("voiceStateText").textContent = title;
  document.getElementById("voiceHintText").textContent = hint;

  const actionBtn = document.getElementById("voiceActionBtn");
  const intBtn = document.getElementById("voiceInterruptBtn");

  actionBtn.classList.toggle("recording", newState === "listening");
  actionBtn.disabled = newState === "thinking";
  actionBtn.textContent = newState === "listening" ? "Tap to Stop & Send" : "Tap to Speak";
  intBtn.classList.toggle("hidden", newState !== "speaking");
}

async function toggleVoiceCapture() {
  if (state.voiceState === "speaking") {
    stopSpeaking();
  }
  if (state.voiceState !== "listening") {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("Microphone not supported in this browser", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      callRecorder = new MediaRecorder(stream);
      callChunks = [];
      callRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) callChunks.push(e.data);
      };
      callRecorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        if (!state.voiceModeOpen) return;
        const blob = new Blob(callChunks, { type: "audio/webm" });
        await uploadVoiceBlob(blob, true);
      };
      callRecorder.start();
      setVoiceOverlayState("listening", "Listening...", "Speak now, then tap Stop");
    } catch (err) {
      showToast("Microphone permission denied", "error");
    }
  } else if (callRecorder) {
    callRecorder.stop();
  }
}

// Speech Synthesis
function pickVoiceForLang(langPref) {
  const candidates = TTS_LOCALE_MAP[langPref] || TTS_LOCALE_MAP.hinglish;
  if (!state.voices.length) return { voice: null, lang: candidates[0] };
  for (const code of candidates) {
    const exact = state.voices.find((v) => v.lang.toLowerCase() === code.toLowerCase());
    if (exact) return { voice: exact, lang: code };
    const prefix = state.voices.find((v) => v.lang.toLowerCase().startsWith(code.split("-")[0]));
    if (prefix) return { voice: prefix, lang: prefix.lang };
  }
  return { voice: state.voices[0], lang: candidates[0] };
}

function speakText(rawText, callbacks = {}) {
  if (!("speechSynthesis" in window)) {
    if (callbacks.onEnd) callbacks.onEnd();
    return;
  }
  window.speechSynthesis.cancel();
  const clean = stripMarkdownForSpeech(rawText);
  if (!clean) {
    if (callbacks.onEnd) callbacks.onEnd();
    return;
  }

  const utter = new SpeechSynthesisUtterance(clean);
  const { voice, lang } = pickVoiceForLang(state.profile?.language_pref || "hinglish");
  if (voice) utter.voice = voice;
  utter.lang = lang;
  utter.rate = state.voiceRate || 1.0;

  utter.onstart = () => { if (callbacks.onStart) callbacks.onStart(); };
  utter.onend = () => { if (callbacks.onEnd) callbacks.onEnd(); };
  utter.onerror = () => { if (callbacks.onEnd) callbacks.onEnd(); };

  window.speechSynthesis.speak(utter);
}

function stopSpeaking() {
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  if (state.voiceModeOpen && state.voiceState === "speaking") {
    setVoiceOverlayState("idle", "Tap mic to speak", "Stopped speaking");
  }
}

// Mistakes Tab
function setMistakeFilter(filter) {
  state.mistakeFilter = filter;
  document.getElementById("filterActiveBtn").classList.toggle("active", filter === "active");
  document.getElementById("filterResolvedBtn").classList.toggle("active", filter === "resolved");
  renderMistakes();
}

function renderMistakes() {
  const listEl = document.getElementById("mistakesList");
  const isResolved = state.mistakeFilter === "resolved";
  const items = isResolved ? state.resolvedMistakes : state.unresolvedMistakes;

  if (!items.length) {
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">${isResolved ? "🏆" : "📓"}</div>
        <p>${
          isResolved
            ? "No resolved mistakes yet. Fix an active mistake to earn +20 XP!"
            : "Make a practice attempt in Coach chat and your mistakes appear here automatically."
        }</p>
      </div>
    `;
    return;
  }

  listEl.innerHTML = items.map((m) => `
    <div class="mistake-card">
      <div class="mistake-top">
        <span class="concept-badge ${isResolved ? "resolved" : ""}">${escapeHtml(m.concept)}</span>
        <span class="mistake-time">${escapeHtml((m.created_at || "").slice(0, 16))}</span>
      </div>
      <div class="mistake-quote">"${escapeHtml(m.example_error || "")}"</div>
      ${
        isResolved
          ? ""
          : `<div class="mistake-actions">
               <button class="btn-practice" type="button" onclick="practiceMistake(${escapeHtml(JSON.stringify(m.concept))}, ${escapeHtml(JSON.stringify(m.example_error || ""))})">
                 Practice This
               </button>
               <button class="btn-resolve" type="button" onclick="resolveMistake(${m.id})">
                 Mark Fixed (+20 XP)
               </button>
             </div>`
      }
    </div>
  `).join("");
}

function practiceMistake(concept, exampleError) {
  switchTab("coach");
  sendChatMessage(`Help me practice and fix my mistake in ${concept}: "${exampleError}"`);
}

async function resolveMistake(mistakeId) {
  try {
    const res = await fetch(`/mistakes/${encodeURIComponent(state.userId)}/${mistakeId}/resolve`, {
      method: "POST",
      headers: { "X-Session-Token": state.token },
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not resolve mistake");

    if (data.xp_awarded > 0) {
      showToast(`Mistake fixed! +${data.xp_awarded} XP`, "success");
    }
    await loadProfile();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// Progress Tab & Preferences
function renderProgressTab() {
  const p = state.profile;
  const lp = p.level_progress || { rank: 1, xp: 0, xp_in_level: 0, progress_pct: 0, xp_to_next: 100 };

  document.getElementById("profileAvatar").textContent = (p.name || "L").charAt(0).toUpperCase();
  document.getElementById("profileName").textContent = p.name;
  document.getElementById("profileHandle").textContent = `@${p.user_id}`;
  document.getElementById("profileRankBadge").textContent = `Rank ${lp.rank} • Skill Lvl ${p.skill_level}/5`;

  document.getElementById("xpCardLabel").textContent = `${lp.xp_in_level} / 100 XP to Rank ${lp.rank + 1}`;
  document.getElementById("xpTotalLabel").textContent = `${lp.xp} XP total`;
  document.getElementById("xpCardFill").style.width = `${lp.progress_pct}%`;

  document.getElementById("statStreak").textContent = `🔥 ${p.streak_days}d`;
  document.getElementById("statTurns").textContent = state.stats.total_turns ?? 0;
  document.getElementById("statFixed").textContent = state.stats.mistakes_resolved ?? 0;

  const paise = p.total_cost_paise || 0;
  document.getElementById("statCost").textContent = paise >= 100 ? `₹${(paise / 100).toFixed(2)}` : `${paise.toFixed(2)}p`;

  // Language grid
  document.getElementById("progressLangGrid").innerHTML = LANGUAGES.map((l) => `
    <button type="button" class="lang-card ${p.language_pref === l.id ? "selected" : ""}" onclick="updatePref({ language_pref: '${l.id}' })">
      <div class="lang-card-title">${escapeHtml(l.name)}</div>
      <div class="lang-card-ex">${escapeHtml(l.ex)}</div>
    </button>
  `).join("");

  // Goal grid
  document.getElementById("progressGoalGrid").innerHTML = GOALS.map((g) => `
    <button type="button" class="goal-chip ${p.goal === g.id ? "selected" : ""}" onclick="updatePref({ goal: '${g.id}' })">
      ${escapeHtml(g.label)}
    </button>
  `).join("");
}

async function updatePref(payload) {
  try {
    const res = await fetch("/preferences", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Session-Token": state.token,
      },
      body: JSON.stringify({ user_id: state.userId, ...payload }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to update preferences");

    closeLangPicker();
    showToast("Preferences updated", "success");
    await loadProfile();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openLangPicker() {
  const current = state.profile?.language_pref || "hinglish";
  document.getElementById("quickLangList").innerHTML = LANGUAGES.map((l) => `
    <button type="button" class="lang-card ${current === l.id ? "selected" : ""}" onclick="updatePref({ language_pref: '${l.id}' })">
      <div class="lang-card-title">${escapeHtml(l.name)}</div>
      <div class="lang-card-ex">${escapeHtml(l.ex)}</div>
    </button>
  `).join("");
  document.getElementById("langPickerModal").classList.remove("hidden");
}

function closeLangPicker() {
  document.getElementById("langPickerModal").classList.add("hidden");
}

async function clearChatKeepMemory() {
  try {
    const res = await fetch(`/history/${encodeURIComponent(state.userId)}/clear`, {
      method: "POST",
      headers: { "X-Session-Token": state.token },
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Could not clear chat");
    showToast("Started fresh chat (XP & Mistakes kept)", "success");
    await loadProfile();
    switchTab("coach");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// Settings & Navigation
function syncSettingsControls() {
  document.getElementById("settingTelemetry").checked = state.telemetryOn;
  document.getElementById("settingAutoVoice").checked = state.autoVoice;
  document.getElementById("settingVoiceRate").value = state.voiceRate;
  document.getElementById("voiceRateValue").textContent = `${state.voiceRate.toFixed(2)}x`;

  const topBtn = document.getElementById("autoVoiceTopBtn");
  topBtn.textContent = state.autoVoice ? "🔊" : "🔇";
  topBtn.classList.toggle("active", state.autoVoice);
}

function toggleAutoVoice(forcedVal = null) {
  state.autoVoice = forcedVal !== null ? Boolean(forcedVal) : !state.autoVoice;
  localStorage.setItem("bc_auto_voice", String(state.autoVoice));
  syncSettingsControls();
  if (!state.autoVoice) stopSpeaking();
  showToast(state.autoVoice ? "Auto-Voice ON" : "Auto-Voice OFF");
}

function updateVoiceRate(val) {
  state.voiceRate = parseFloat(val);
  localStorage.setItem("bc_voice_rate", String(state.voiceRate));
  document.getElementById("voiceRateValue").textContent = `${state.voiceRate.toFixed(2)}x`;
}

function toggleTelemetry(checked) {
  state.telemetryOn = Boolean(checked);
  localStorage.setItem("bc_telemetry", String(state.telemetryOn));
  renderChatHistory();
}

function switchTab(tabName) {
  const map = {
    coach: ["tabCoach", "navCoach"],
    mistakes: ["tabMistakes", "navMistakes"],
    progress: ["tabProgress", "navProgress"],
  };
  Object.entries(map).forEach(([key, [panelId, navId]]) => {
    const active = key === tabName;
    document.getElementById(panelId).classList.toggle("active", active);
    document.getElementById(navId).classList.toggle("active", active);
  });
}
