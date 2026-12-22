const LANGUAGES = [
  { id: "hinglish", name: "Hinglish", sub: "Hindi-English", ex: "Dekho, simple rule hai...", femaleVoice: "Swara", maleVoice: "Madhur" },
  { id: "tenglish", name: "Tenglish", sub: "Telugu-English", ex: "Choodu, simple rule enti ante...", femaleVoice: "Shruti", maleVoice: "Mohan" },
  { id: "tanglish", name: "Tanglish", sub: "Tamil-English", ex: "Paaru, simple rule enna na...", femaleVoice: "Pallavi", maleVoice: "Valluvar" },
  { id: "marathi", name: "Marathi", sub: "Marathi-English", ex: "Bagh, simple rule ahe...", femaleVoice: "Aarohi", maleVoice: "Manohar" },
  { id: "english", name: "English", sub: "Indian English", ex: "Look, here is a simple rule...", femaleVoice: "Neerja", maleVoice: "Prabhat" },
];

const TOPICS = [
  {
    id: "tenses",
    title: "Spoken English & Tenses",
    desc: "Daily habits, past vs present, common Indian mistakes",
    lessonPrompt: {
      hinglish: "Sir mujhe tense samajh nahi aa raha, sikhao",
      tenglish: "Sir naku tenses artham kavadam ledu, nerpinchandi",
      tanglish: "Sir enaku tenses puriyala, solli kudunga",
      marathi: "Sir mala tenses samjat nahit, shikva",
      english: "I want to learn English tenses",
    },
    quizPrompt: {
      hinglish: "Ready hoon, tenses ka 3Q quiz lo",
      tenglish: "Ready unnanu, tenses 3Q quiz ivvandi",
      tanglish: "Ready-a iruken, tenses 3Q quiz kudunga",
      marathi: "Ready ahe, tenses cha 3Q quiz ghya",
      english: "I am ready for a 3-question tenses quiz",
    },
  },
  {
    id: "interview_intro",
    title: "Interview Self-Intro",
    desc: "30-sec intro, 'Myself' fixes, 'Why hire you?'",
    lessonPrompt: {
      hinglish: "Kal interview hai, self intro sikhao",
      tenglish: "Repu interview undi, self intro nerpinchandi",
      tanglish: "Naalaiku interview iruku, self intro sollunga",
      marathi: "Udya interview ahe, self intro shikva",
      english: "Help me prepare my interview self intro",
    },
    quizPrompt: {
      hinglish: "Ready hoon, interview intro ka 3Q quiz lo",
      tenglish: "Ready unnanu, interview intro 3Q quiz ivvandi",
      tanglish: "Ready-a iruken, interview intro 3Q quiz kudunga",
      marathi: "Ready ahe, interview intro cha 3Q quiz ghya",
      english: "I am ready for an interview intro quiz",
    },
  },
  {
    id: "excel_basics",
    title: "Excel Basics & VLOOKUP",
    desc: "SUM, AVERAGE, COUNT, exact-match VLOOKUP",
    lessonPrompt: {
      hinglish: "Excel mein SUM aur VLOOKUP basics sikhao",
      tenglish: "Excel lo SUM mariyu VLOOKUP basics nerpinchandi",
      tanglish: "Excel la SUM and VLOOKUP basics sollunga",
      marathi: "Excel madhe SUM ani VLOOKUP basics shikva",
      english: "Teach me SUM and VLOOKUP basics in Excel",
    },
    quizPrompt: {
      hinglish: "Ready hoon, Excel basics ka 3Q quiz lo",
      tenglish: "Ready unnanu, Excel basics 3Q quiz ivvandi",
      tanglish: "Ready-a iruken, Excel basics 3Q quiz kudunga",
      marathi: "Ready ahe, Excel basics cha 3Q quiz ghya",
      english: "I am ready for an Excel basics quiz",
    },
  },
];

const LOCALIZED_UI = {
  hinglish: {
    greeting: "Namaste",
    welcomeTitle: "Namaste! Main BhashaCoach hoon.",
    welcomeDesc: "Apna topic upar Home tab se chuno ya neeche likho / bolo.",
    placeholder: "Hinglish ya English mein likho...",
  },
  tenglish: {
    greeting: "Namaskaram",
    welcomeTitle: "Namaskaram! Nenu BhashaCoach ni.",
    welcomeDesc: "Meeru Home tab lo topic pick cheyyandi leda ikkada type cheyyandi.",
    placeholder: "Tenglish leda English lo type cheyyi...",
  },
  tanglish: {
    greeting: "Vanakkam",
    welcomeTitle: "Vanakkam! Naan BhashaCoach.",
    welcomeDesc: "Home tab la topic select pannunga illa inga type pannunga.",
    placeholder: "Tanglish illa English la type pannu...",
  },
  marathi: {
    greeting: "Namaskar",
    welcomeTitle: "Namaskar! Mi BhashaCoach ahe.",
    welcomeDesc: "Home tab madhun topic nivda kinva khali liha.",
    placeholder: "Marathi ki English madhe liha...",
  },
  english: {
    greeting: "Welcome back",
    welcomeTitle: "Hello! I am BhashaCoach.",
    welcomeDesc: "Pick a topic from Home or type your question below.",
    placeholder: "Type your message in English...",
  },
};

const state = {
  accessToken: localStorage.getItem("bc_access_token") || "",
  refreshToken: localStorage.getItem("bc_refresh_token") || "",
  user: null,
  profile: null,
  unresolvedMistakes: [],
  resolvedMistakes: [],
  stats: {},
  history: [],
  sessions: [],
  activeSessionId: null,
  activeSession: null,
  activeSessionLanguage: null,
  authMode: "signin",
  pendingEmail: "",
  resendCooldown: 0,
  mistakeFilter: "active",
  telemetryOn: localStorage.getItem("bc_telemetry") === "true",
  autoVoice: localStorage.getItem("bc_auto_voice") === "true",
  voiceRate: parseFloat(localStorage.getItem("bc_voice_rate") || "1.0"),
  isBusy: false,
  voiceModeOpen: false,
  voiceState: "idle",
  activeTab: "home",
};

const SILENT_WAV_URI = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";
const sharedAudio = new Audio();
let audioUnlocked = false;
let activeAudioUrl = null;
let activeReplayBtn = null;
let latestTtsRequestId = 0;
let ttsAbortController = null;
const ttsBlobCache = new Map();

function unlockAudioPlayback() {
  if (audioUnlocked) return;
  try {
    sharedAudio.src = SILENT_WAV_URI;
    sharedAudio.muted = true;
    const p = sharedAudio.play();
    if (p && typeof p.then === "function") {
      p.then(() => {
        sharedAudio.pause();
        sharedAudio.currentTime = 0;
        sharedAudio.muted = false;
        audioUnlocked = true;
      }).catch(() => {
        sharedAudio.muted = false;
      });
    }
  } catch (_) {
    sharedAudio.muted = false;
  }
}

let quickRecorder = null;
let quickChunks = [];
let quickRecording = false;
let callRecorder = null;
let callChunks = [];

// Init
document.addEventListener("DOMContentLoaded", async () => {
  syncSettingsControls();
  const hashHandled = await handleEmailVerificationHash();
  if (hashHandled) return;

  if (state.accessToken) {
    const ok = await fetchMe();
    if (ok) {
      hideAuthOverlay();
      switchTab("home");
      return;
    }
  }
  showAuthOverlay();
});

async function handleEmailVerificationHash() {
  const rawHash = window.location.hash || "";
  if (!rawHash || rawHash.length < 2) return false;
  const params = new URLSearchParams(rawHash.slice(1));
  const accessToken = params.get("access_token");
  const refreshToken = params.get("refresh_token");
  const errorDesc = params.get("error_description");

  if (errorDesc) {
    window.history.replaceState({}, "", window.location.pathname);
    showAuthOverlay();
    showAuthError(errorDesc.replace(/\+/g, " "));
    return true;
  }

  if (accessToken) {
    state.accessToken = accessToken;
    state.refreshToken = refreshToken || "";
    localStorage.setItem("bc_access_token", state.accessToken);
    if (state.refreshToken) localStorage.setItem("bc_refresh_token", state.refreshToken);
    window.history.replaceState({}, "", window.location.pathname);

    const ok = await fetchMe();
    if (ok) {
      hideAuthOverlay();
      switchTab("home");
      showToast("Email verified! Welcome to BhashaCoach", "success");
      return true;
    }
  }
  return false;
}

// Authenticated Fetch with Auto-Refresh
async function apiFetch(url, options = {}, retry = true) {
  const headers = { ...(options.headers || {}) };
  if (state.accessToken) {
    headers["Authorization"] = `Bearer ${state.accessToken}`;
  }
  const resp = await fetch(url, { ...options, headers });

  if (resp.status === 401 && retry && state.refreshToken) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      return apiFetch(url, options, false);
    }
    forceLogout();
  }
  return resp;
}

async function tryRefreshToken() {
  if (!state.refreshToken) return false;
  try {
    const resp = await fetch("/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: state.refreshToken }),
    });
    if (!resp.ok) return false;
    const data = await resp.json();
    state.accessToken = data.access_token;
    state.refreshToken = data.refresh_token;
    localStorage.setItem("bc_access_token", state.accessToken);
    localStorage.setItem("bc_refresh_token", state.refreshToken);
    return true;
  } catch (_) {
    return false;
  }
}

async function fetchMe() {
  try {
    const resp = await apiFetch("/auth/me");
    if (!resp.ok) return false;
    const data = await resp.json();
    state.user = data.user;
    await applySnapshot(data.snapshot);
    return true;
  } catch (_) {
    return false;
  }
}

async function loadProfile() {
  const resp = await apiFetch("/profile");
  if (!resp.ok) return;
  const snapshot = await resp.json();
  await applySnapshot(snapshot);
}

function getSessionStorageKey() {
  return state.user?.id ? `bc_active_session_${state.user.id}` : "bc_active_session";
}

function saveActiveSessionId(id) {
  state.activeSessionId = id || null;
  const key = getSessionStorageKey();
  if (id) {
    localStorage.setItem(key, id);
  } else {
    localStorage.removeItem(key);
  }
}

async function applySnapshot(snapshot) {
  if (!snapshot) return;
  state.profile = snapshot.profile;
  state.unresolvedMistakes = snapshot.unresolved_mistakes || [];
  state.resolvedMistakes = snapshot.resolved_mistakes || [];
  state.stats = snapshot.stats || {};
  state.sessions = snapshot.sessions || [];

  const savedId = state.activeSessionId || localStorage.getItem(getSessionStorageKey());
  if (savedId && state.sessions.some((s) => s.id === savedId)) {
    state.activeSessionId = savedId;
    state.activeSession = state.sessions.find((s) => s.id === savedId) || null;
    state.activeSessionLanguage = state.activeSession?.language_pref || state.profile?.language_pref || "hinglish";
    if (!state.history.length) {
      await loadSessionMessages(savedId, false);
    }
  } else if (state.sessions.length > 0 && !state.activeSessionId) {
    const first = state.sessions[0];
    saveActiveSessionId(first.id);
    state.activeSession = first;
    state.activeSessionLanguage = first.language_pref || state.profile?.language_pref || "hinglish";
    await loadSessionMessages(first.id, false);
  } else if (!state.sessions.length) {
    saveActiveSessionId(null);
    state.activeSession = null;
    state.activeSessionLanguage = null;
    state.history = [];
  }
  renderAll();
}

// Auth UI
function showAuthOverlay() {
  document.getElementById("authOverlay").classList.remove("hidden");
}

function hideAuthOverlay() {
  document.getElementById("authOverlay").classList.add("hidden");
}

function showAuthError(msg) {
  const el = document.getElementById("authError");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function resetPasswordVisibility() {
  const input = document.getElementById("authPassword");
  const btn = document.getElementById("togglePasswordBtn");
  if (!input || !btn) return;
  input.type = "password";
  btn.setAttribute("aria-label", "Show password");
  btn.setAttribute("aria-pressed", "false");
  btn.querySelector(".icon-eye")?.classList.remove("hidden");
  btn.querySelector(".icon-eye-off")?.classList.add("hidden");
}

function togglePasswordVisibility(inputId, btn) {
  const input = document.getElementById(inputId);
  if (!input || !btn) return;
  const showing = input.type === "text";
  input.type = showing ? "password" : "text";
  btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
  btn.setAttribute("aria-pressed", showing ? "false" : "true");
  btn.querySelector(".icon-eye")?.classList.toggle("hidden", !showing);
  btn.querySelector(".icon-eye-off")?.classList.toggle("hidden", showing);
  input.focus({ preventScroll: true });
}

function setAuthMode(mode) {
  state.authMode = mode;
  document.getElementById("tabSignIn").classList.toggle("active", mode === "signin");
  document.getElementById("tabSignUp").classList.toggle("active", mode === "signup");
  document.getElementById("signupNameGroup").classList.toggle("hidden", mode === "signin");
  document.getElementById("authName").required = mode === "signup";
  document.getElementById("authPassword").autocomplete = mode === "signin" ? "current-password" : "new-password";
  document.getElementById("authSubmitBtn").textContent = mode === "signin" ? "Sign In" : "Create Account";
  document.getElementById("authError").classList.add("hidden");
  resetPasswordVisibility();
}

async function handleAuthSubmit(e) {
  e.preventDefault();
  document.getElementById("authError").classList.add("hidden");

  const email = document.getElementById("authEmail").value.trim();
  const password = document.getElementById("authPassword").value;
  const name = document.getElementById("authName").value.trim();
  const btn = document.getElementById("authSubmitBtn");
  btn.disabled = true;

  try {
    if (state.authMode === "signup") {
      const resp = await fetch("/auth/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, email, password }),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Sign up failed");

      if (data.verification_required) {
        showVerificationPending(email);
      } else if (data.access_token) {
        state.accessToken = data.access_token;
        state.refreshToken = data.refresh_token || "";
        localStorage.setItem("bc_access_token", state.accessToken);
        if (state.refreshToken) localStorage.setItem("bc_refresh_token", state.refreshToken);
        await fetchMe();
        hideAuthOverlay();
        switchTab("home");
      }
    } else {
      const resp = await fetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const data = await resp.json();
      if (resp.status === 403 && data.detail?.code === "email_not_confirmed") {
        showVerificationPending(email);
        return;
      }
      if (!resp.ok) {
        const errMsg = typeof data.detail === "string" ? data.detail : data.detail?.detail || "Invalid credentials";
        throw new Error(errMsg);
      }

      state.accessToken = data.access_token;
      state.refreshToken = data.refresh_token || "";
      state.user = data.user;
      localStorage.setItem("bc_access_token", state.accessToken);
      if (state.refreshToken) localStorage.setItem("bc_refresh_token", state.refreshToken);
      await applySnapshot(data.snapshot);
      hideAuthOverlay();
      switchTab("home");
      showToast(`Welcome back, ${state.profile.name}!`);
    }
  } catch (err) {
    showAuthError(err.message);
  } finally {
    btn.disabled = false;
    resetPasswordVisibility();
  }
}

function showVerificationPending(email) {
  state.pendingEmail = email;
  document.getElementById("verifyEmailDisplay").textContent = email;
  document.getElementById("authFormWrap").classList.add("hidden");
  document.getElementById("verifyPendingWrap").classList.remove("hidden");
  document.getElementById("verifyError").classList.add("hidden");
}

function backToSignIn() {
  document.getElementById("verifyPendingWrap").classList.add("hidden");
  document.getElementById("authFormWrap").classList.remove("hidden");
  setAuthMode("signin");
}

async function handleResendVerification() {
  if (state.resendCooldown > 0 || !state.pendingEmail) return;
  const errEl = document.getElementById("verifyError");
  errEl.classList.add("hidden");
  const btn = document.getElementById("resendBtn");
  btn.disabled = true;

  try {
    const resp = await fetch("/auth/resend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: state.pendingEmail }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Could not resend email");
    showToast("Verification email resent!", "success");
    startResendCooldown(30);
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
    btn.disabled = false;
  }
}

function startResendCooldown(seconds) {
  state.resendCooldown = seconds;
  const btn = document.getElementById("resendBtn");
  const tick = () => {
    if (state.resendCooldown <= 0) {
      btn.disabled = false;
      btn.textContent = "Resend verification email";
      return;
    }
    btn.disabled = true;
    btn.textContent = `Resend available in ${state.resendCooldown}s`;
    state.resendCooldown -= 1;
    setTimeout(tick, 1000);
  };
  tick();
}

async function signOut() {
  try {
    if (state.accessToken) {
      await fetch("/auth/logout", {
        method: "POST",
        headers: { "Authorization": `Bearer ${state.accessToken}` },
      });
    }
  } catch (_) {}
  closeSettingsDrawer();
  forceLogout();
}

function forceLogout() {
  stopSpeaking();
  localStorage.removeItem("bc_access_token");
  localStorage.removeItem("bc_refresh_token");
  state.accessToken = "";
  state.refreshToken = "";
  state.user = null;
  state.profile = null;
  state.history = [];
  state.sessions = [];
  state.activeSessionId = null;
  state.activeSession = null;
  state.activeSessionLanguage = null;
  backToSignIn();
  showAuthOverlay();
}

// Rendering
function renderAll() {
  if (!state.profile) return;
  const p = state.profile;
  const lp = p.level_progress || { rank: 1, xp: 0, xp_in_level: 0, progress_pct: 0 };
  const langObj = LANGUAGES.find((l) => l.id === p.language_pref) || LANGUAGES[0];
  const topicObj = TOPICS.find((t) => t.id === p.goal) || TOPICS[1];
  const voiceName = p.voice_gender === "male" ? langObj.maleVoice : langObj.femaleVoice;

  // Top bar
  const activeLangId = (state.activeTab === "coach" && state.activeSessionLanguage)
    ? state.activeSessionLanguage
    : p.language_pref;
  const activeLangObj = LANGUAGES.find((l) => l.id === activeLangId) || langObj;
  const activeVoiceName = p.voice_gender === "male" ? activeLangObj.maleVoice : activeLangObj.femaleVoice;

  document.getElementById("topStreak").textContent = `🔥 ${p.streak_days}d`;
  document.getElementById("topContextBadge").textContent = `${activeLangObj.name} • ${activeVoiceName}`;
  document.getElementById("topContextBadge").classList.toggle("hidden", state.activeTab !== "coach");
  document.getElementById("settingsAvatarBtn").textContent = (p.name || "L").charAt(0).toUpperCase();

  // Settings drawer
  document.getElementById("drawerAvatar").textContent = (p.name || "L").charAt(0).toUpperCase();
  document.getElementById("drawerName").textContent = p.name;
  document.getElementById("drawerEmail").textContent = p.email || state.user?.email || "";
  document.getElementById("genderFemaleBtn").classList.toggle("active", p.voice_gender !== "male");
  document.getElementById("genderMaleBtn").classList.toggle("active", p.voice_gender === "male");

  // Mistakes badge
  const badge = document.getElementById("mistakesNavBadge");
  const activeCount = state.unresolvedMistakes.length;
  badge.textContent = activeCount;
  badge.classList.toggle("hidden", activeCount === 0);

  // Home tab
  const loc = LOCALIZED_UI[p.language_pref] || LOCALIZED_UI.hinglish;
  document.getElementById("homeGreeting").textContent = `${loc.greeting}, ${p.name}`;
  document.getElementById("homeLevelBadge").textContent = `Lvl ${lp.rank} • Skill ${p.skill_level}/5`;
  document.getElementById("homeXpLabel").textContent = `${lp.xp_in_level} / 100 XP to Rank ${lp.rank + 1}`;
  document.getElementById("homeXpTotal").textContent = `${lp.xp} XP`;
  document.getElementById("homeXpFill").style.width = `${lp.progress_pct}%`;
  document.getElementById("homeStatStreak").textContent = `🔥 ${p.streak_days}d`;
  document.getElementById("homeStatTurns").textContent = state.stats.total_turns ?? 0;
  document.getElementById("homeStatFixed").textContent = state.stats.mistakes_resolved ?? 0;

  const costPill = document.getElementById("homeCostPill");
  costPill.classList.toggle("hidden", !state.telemetryOn);
  const paise = p.total_cost_paise || 0;
  document.getElementById("homeStatCost").textContent = paise >= 100 ? `₹${(paise / 100).toFixed(2)}` : `${paise.toFixed(2)}p`;

  renderHomeLanguages();
  renderHomeTopics();
  renderHomeRecentChats();

  // Coach tab
  const sessionTitle = state.activeSession?.title || "New Chat";
  document.getElementById("coachSessionTitle").textContent = sessionTitle;
  document.getElementById("voiceLangLabel").textContent = `${activeLangObj.name} • ${activeVoiceName}`;
  renderQuickChips();
  renderChatHistory();

  // Mistakes tab
  renderMistakes();
}

function renderHomeLanguages() {
  const p = state.profile;
  const grid = document.getElementById("homeLangGrid");
  grid.innerHTML = LANGUAGES.map((l) => {
    const voice = p.voice_gender === "male" ? l.maleVoice : l.femaleVoice;
    return `
      <button type="button" class="lang-card ${p.language_pref === l.id ? "selected" : ""}" onclick="updatePref({ language_pref: '${l.id}' })">
        <div class="lang-card-top">
          <span class="lang-card-title">${escapeHtml(l.name)}</span>
          <span class="lang-card-voice">${escapeHtml(voice)}</span>
        </div>
        <div class="lang-card-ex">${escapeHtml(l.ex)}</div>
      </button>
    `;
  }).join("");
}

function renderHomeTopics() {
  const p = state.profile;
  const list = document.getElementById("homeTopicsList");
  list.innerHTML = TOPICS.map((t) => {
    const isActive = p.goal === t.id;
    return `
      <div class="topic-card ${isActive ? "active" : ""}">
        <div class="topic-head">
          <div>
            <div class="topic-title">${escapeHtml(t.title)}</div>
            <div class="topic-desc">${escapeHtml(t.desc)}</div>
          </div>
          ${isActive ? '<span class="active-dot">Active</span>' : ""}
        </div>
        <div class="topic-actions">
          <button class="btn-topic-primary" type="button" onclick="startTopic('${t.id}', 'lesson')">Start Lesson</button>
          <button class="btn-topic-quiz" type="button" onclick="startTopic('${t.id}', 'quiz')">3Q Quiz</button>
        </div>
      </div>
    `;
  }).join("");
}

function renderHomeRecentChats() {
  const container = document.getElementById("homeRecentChats");
  const viewAllBtn = document.getElementById("homeViewAllBtn");
  const sessions = state.sessions || [];
  viewAllBtn.classList.toggle("hidden", sessions.length <= 4);

  if (!sessions.length) {
    container.innerHTML = `<div class="recent-empty">No chats yet. Pick a topic above to start your first lesson!</div>`;
    return;
  }

  container.innerHTML = sessions.slice(0, 4).map((s) => {
    const langName = (LANGUAGES.find((l) => l.id === s.language_pref) || LANGUAGES[0]).name;
    const topicLabel = (TOPICS.find((t) => t.id === s.topic)?.title || "General").split(" ")[0];
    const preview = s.last_message_preview || "Tap to continue this chat";
    return `
      <button type="button" class="recent-chat-card" onclick="openSessionInCoach('${escapeHtml(s.id)}')">
        <div class="recent-chat-top">
          <span class="recent-chat-title">${escapeHtml(s.title)}</span>
          <div class="recent-chat-meta">
            <span class="mini-pill">${escapeHtml(topicLabel)}</span>
            <span class="mini-pill lang">${escapeHtml(langName)}</span>
          </div>
        </div>
        <div class="recent-chat-preview">${escapeHtml(preview)}</div>
        <div class="recent-chat-foot">${s.message_count || 0} msgs • ${escapeHtml((s.updated_at || "").slice(0, 16))}</div>
      </button>
    `;
  }).join("");
}

async function createSession(topic = "general", title = null) {
  const resp = await apiFetch("/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      topic,
      language_pref: state.profile?.language_pref || "hinglish",
      title,
    }),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.detail || "Could not create session");
  const sess = data.session;
  saveActiveSessionId(sess.id);
  state.activeSession = sess;
  state.activeSessionLanguage = sess.language_pref || state.profile?.language_pref || "hinglish";
  state.history = [];
  state.sessions = [sess, ...state.sessions.filter((s) => s.id !== sess.id)];
  renderAll();
  return sess;
}

async function loadSessionMessages(sessionId, shouldRender = true) {
  const resp = await apiFetch(`/sessions/${encodeURIComponent(sessionId)}/messages`);
  if (!resp.ok) return false;
  const data = await resp.json();
  state.activeSession = data.session;
  state.activeSessionLanguage = data.session.language_pref || state.profile?.language_pref || "hinglish";
  saveActiveSessionId(data.session.id);
  state.history = data.messages || [];
  if (shouldRender) renderAll();
  return true;
}

async function openSessionInCoach(sessionId) {
  stopSpeaking();
  closeHistoryDrawer();
  await loadSessionMessages(sessionId, true);
  switchTab("coach");
}

async function startFreshChat() {
  stopSpeaking();
  try {
    await createSession("general", "New Chat");
    switchTab("coach");
    document.getElementById("msgInput").focus();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function openHistoryDrawer() {
  document.getElementById("historyModal").classList.remove("hidden");
  try {
    const resp = await apiFetch("/sessions");
    if (resp.ok) {
      const data = await resp.json();
      state.sessions = data.sessions || [];
    }
  } catch (_) {}
  renderHistoryDrawer();
}

function closeHistoryDrawer() {
  document.getElementById("historyModal").classList.add("hidden");
}

function renderHistoryDrawer() {
  const listEl = document.getElementById("historyDrawerList");
  if (!state.sessions.length) {
    listEl.innerHTML = `<div class="recent-empty">No saved chats yet. Tap + New to start!</div>`;
    return;
  }

  listEl.innerHTML = state.sessions.map((s) => {
    const isActive = s.id === state.activeSessionId;
    const langName = (LANGUAGES.find((l) => l.id === s.language_pref) || LANGUAGES[0]).name;
    const topicLabel = (TOPICS.find((t) => t.id === s.topic)?.title || "General").split(" ")[0];
    const preview = s.last_message_preview || "Empty chat";
    return `
      <div class="history-row ${isActive ? "active" : ""}">
        <button type="button" class="history-row-main" onclick="openSessionInCoach('${escapeHtml(s.id)}')">
          <div class="recent-chat-top">
            <span class="recent-chat-title">${escapeHtml(s.title)}</span>
            <div class="recent-chat-meta">
              <span class="mini-pill">${escapeHtml(topicLabel)}</span>
              <span class="mini-pill lang">${escapeHtml(langName)}</span>
            </div>
          </div>
          <div class="recent-chat-preview">${escapeHtml(preview)}</div>
        </button>
        <button type="button" class="btn-delete-sess" title="Delete chat" onclick="deleteSessionById('${escapeHtml(s.id)}')">🗑</button>
      </div>
    `;
  }).join("");
}

async function createNewSessionFromDrawer() {
  closeHistoryDrawer();
  await startFreshChat();
}

async function deleteSessionById(sessionId) {
  if (!confirm("Delete this chat session? Your XP and Mistakes will stay safe.")) return;
  try {
    const resp = await apiFetch(`/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
    if (!resp.ok) throw new Error("Failed to delete chat");
    state.sessions = state.sessions.filter((s) => s.id !== sessionId);
    if (state.activeSessionId === sessionId) {
      if (state.sessions.length > 0) {
        await loadSessionMessages(state.sessions[0].id, false);
      } else {
        saveActiveSessionId(null);
        state.activeSession = null;
        state.activeSessionLanguage = null;
        state.history = [];
      }
    }
    showToast("Chat deleted", "success");
    renderHistoryDrawer();
    renderAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function startTopic(topicId, mode) {
  unlockAudioPlayback();
  await updatePref({ goal: topicId }, true);
  const lang = state.profile?.language_pref || "hinglish";
  const topic = TOPICS.find((t) => t.id === topicId) || TOPICS[0];
  const label = mode === "quiz" ? "3Q Quiz" : "Lesson";
  await createSession(topicId, `${topic.title} · ${label}`);
  const prompt = mode === "quiz"
    ? (topic.quizPrompt[lang] || topic.quizPrompt.hinglish)
    : (topic.lessonPrompt[lang] || topic.lessonPrompt.hinglish);
  switchTab("coach");
  await sendChatMessage(prompt);
}

async function launchVoiceFromHome() {
  unlockAudioPlayback();
  switchTab("coach");
  openVoiceMode();
}

async function updatePref(payload, silent = false) {
  try {
    const resp = await apiFetch("/preferences", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Failed to update preferences");
    state.profile = data.profile;
    renderAll();
    if (!silent) showToast("Preferences updated", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function getActiveCoachLanguage() {
  return state.activeSessionLanguage || state.profile?.language_pref || "hinglish";
}

// Coach Chat
function renderQuickChips() {
  const lang = getActiveCoachLanguage();
  const goal = state.activeSession?.topic && state.activeSession.topic !== "general"
    ? state.activeSession.topic
    : (state.profile?.goal || "interview_intro");
  const loc = LOCALIZED_UI[lang] || LOCALIZED_UI.hinglish;
  document.getElementById("msgInput").placeholder = loc.placeholder;

  const activeTopic = TOPICS.find((t) => t.id === goal) || TOPICS[0];
  const chips = [
    { label: `Start ${activeTopic.title.split(" ")[0]}`, msg: activeTopic.lessonPrompt[lang] || activeTopic.lessonPrompt.hinglish },
    { label: "3Q Quiz", msg: activeTopic.quizPrompt[lang] || activeTopic.quizPrompt.hinglish },
    { label: "Check my sentence", msg: "Check my English: Myself Kiran and I am going office daily" },
  ];

  document.getElementById("quickChips").innerHTML = chips.map((c) => `
    <button class="chip-btn" type="button" onclick="sendQuickPrompt(${escapeHtml(JSON.stringify(c.msg))})">
      ${escapeHtml(c.label)}
    </button>
  `).join("");
}

function renderChatHistory() {
  const scroll = document.getElementById("chatScroll");
  const lang = state.profile?.language_pref || "hinglish";
  const loc = LOCALIZED_UI[lang] || LOCALIZED_UI.hinglish;

  if (!state.history.length) {
    scroll.innerHTML = `
      <div class="welcome-card">
        <h3>${escapeHtml(loc.welcomeTitle)}</h3>
        <p>${escapeHtml(loc.welcomeDesc)}</p>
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

  let listenBtn = null;
  if (role !== "user") {
    const actions = document.createElement("div");
    actions.className = "msg-actions";

    listenBtn = document.createElement("button");
    listenBtn.className = "replay-btn";
    listenBtn.type = "button";
    listenBtn.textContent = "🔊 Listen";
    listenBtn.onclick = () => {
      unlockAudioPlayback();
      playNeuralTTS(text, listenBtn);
    };
    actions.appendChild(listenBtn);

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
  if (scrollToBottom) scroll.scrollTop = scroll.scrollHeight;
  return { row, listenBtn };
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
  unlockAudioPlayback();
  document.getElementById("msgInput").value = text;
  sendChatMessage();
}

function applyTurnStateUpdate(data, userText) {
  const prevLevel = state.profile?.skill_level || 1;
  const delta = data.profile_delta;
  if (state.profile && delta) {
    state.profile.xp = delta.xp ?? state.profile.xp;
    state.profile.skill_level = delta.skill_level ?? state.profile.skill_level;
    state.profile.streak_days = delta.streak_days ?? state.profile.streak_days;
    state.profile.total_cost_paise = delta.total_cost_paise ?? state.profile.total_cost_paise;
    const xp = Math.max(0, state.profile.xp || 0);
    state.profile.level_progress = {
      rank: Math.floor(xp / 100) + 1,
      xp,
      xp_in_level: xp % 100,
      xp_for_level: 100,
      xp_to_next: 100 - (xp % 100),
      progress_pct: xp % 100,
    };
  }

  state.stats.total_turns = (state.stats.total_turns || 0) + 1;

  if (data.session_id) {
    saveActiveSessionId(data.session_id);
    const title = data.session_title || state.activeSession?.title || "New Chat";
    const preview = (data.reply || userText || "").replace(/\n/g, " ").trim().slice(0, 70);
    const existingIdx = state.sessions.findIndex((s) => s.id === data.session_id);
    if (existingIdx >= 0) {
      const updated = {
        ...state.sessions[existingIdx],
        title,
        last_message_preview: preview,
        message_count: (state.sessions[existingIdx].message_count || 0) + 2,
      };
      state.sessions.splice(existingIdx, 1);
      state.sessions.unshift(updated);
      state.activeSession = updated;
    } else {
      const created = {
        id: data.session_id,
        title,
        topic: state.profile?.goal || "general",
        language_pref: state.profile?.language_pref || "hinglish",
        message_count: 2,
        last_message_preview: preview,
        updated_at: new Date().toISOString(),
      };
      state.sessions.unshift(created);
      state.activeSession = created;
    }
  }

  // Update header, hero, and recent chats without re-rendering chat history
  if (state.profile) {
    const p = state.profile;
    const lp = p.level_progress || { rank: 1, xp: 0, xp_in_level: 0, progress_pct: 0 };
    document.getElementById("topStreak").textContent = `🔥 ${p.streak_days}d`;
    document.getElementById("homeLevelBadge").textContent = `Lvl ${lp.rank} • Skill ${p.skill_level}/5`;
    document.getElementById("homeXpLabel").textContent = `${lp.xp_in_level} / 100 XP to Rank ${lp.rank + 1}`;
    document.getElementById("homeXpTotal").textContent = `${lp.xp} XP`;
    document.getElementById("homeXpFill").style.width = `${lp.progress_pct}%`;
    document.getElementById("homeStatStreak").textContent = `🔥 ${p.streak_days}d`;
    document.getElementById("homeStatTurns").textContent = state.stats.total_turns ?? 0;
    const paise = p.total_cost_paise || 0;
    document.getElementById("homeStatCost").textContent = paise >= 100 ? `₹${(paise / 100).toFixed(2)}` : `${paise.toFixed(2)}p`;
    document.getElementById("coachSessionTitle").textContent = state.activeSession?.title || "New Chat";
    renderHomeRecentChats();
  }

  if (data.mistake_logged) {
    showToast("Saved to Mistake Notebook", "amber");
    loadProfile(); // Fetch updated mistake IDs only when a mistake was actually logged
  }
  if (data.skill_level && data.skill_level > prevLevel) {
    showToast(`Level Up! Skill Level ${data.skill_level}/5 (+${data.xp_earned} XP)`, "success");
  } else if (data.xp_earned > 0) {
    showToast(`+${data.xp_earned} XP`, "success");
  }
}

async function sendChatMessage(overrideText = null) {
  if (state.isBusy || !state.accessToken) return;
  unlockAudioPlayback();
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
    const resp = await apiFetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        session_id: state.activeSessionId,
        topic: state.activeSession?.topic || state.profile?.goal || "interview_intro",
        language_pref: getActiveCoachLanguage(),
        prompt_version: "v3_optimized",
      }),
    });
    const data = await resp.json();
    removeTypingIndicator();
    if (!resp.ok) throw new Error(data.detail || "Chat error");

    state.history.push({
      role: "assistant",
      content: data.reply,
      latency_ms: data.latency_ms,
      cost_paise: data.cost_paise,
      tool_used: (data.tools_called || []).join(","),
    });

    const { listenBtn } = appendChatBubble("assistant", data.reply, data);
    applyTurnStateUpdate(data, text);

    if (state.autoVoice && !state.voiceModeOpen) {
      playNeuralTTS(data.reply, listenBtn);
    }
  } catch (err) {
    removeTypingIndicator();
    appendChatBubble("assistant", "Network error. Please try again.");
  } finally {
    state.isBusy = false;
    document.getElementById("sendBtn").disabled = false;
    input.focus();
  }
}

// Neural Indian TTS Playback (Single Shared Audio Element — Zero speechSynthesis)
function stopSpeaking() {
  latestTtsRequestId += 1;
  if (ttsAbortController) {
    ttsAbortController.abort();
    ttsAbortController = null;
  }
  sharedAudio.pause();
  sharedAudio.removeAttribute("src");
  sharedAudio.load();
  activeAudioUrl = null;
  if (activeReplayBtn) {
    activeReplayBtn.textContent = "🔊 Listen";
    activeReplayBtn.classList.remove("playing");
    activeReplayBtn = null;
  }
  if (state.voiceModeOpen && state.voiceState === "speaking") {
    setVoiceOverlayState("idle", "Tap mic to speak", "Stopped speaking");
  }
}

function _getTtsCacheKey(rawText) {
  const lang = getActiveCoachLanguage();
  const gender = state.profile?.voice_gender || "female";
  const rate = state.voiceRate || 1.0;
  return `${lang}|${gender}|${rate}|${rawText}`;
}

async function playNeuralTTS(rawText, btnEl = null, callbacks = {}) {
  stopSpeaking();
  const reqId = latestTtsRequestId;
  const cacheKey = _getTtsCacheKey(rawText);

  if (btnEl) {
    activeReplayBtn = btnEl;
    btnEl.textContent = "⏳ Loading...";
    btnEl.classList.add("playing");
  }

  let blobUrl = ttsBlobCache.get(cacheKey) || null;
  let ttsEngine = "cached";

  if (!blobUrl) {
    if (callbacks.onLoading) callbacks.onLoading();
    ttsAbortController = new AbortController();
    try {
      const resp = await apiFetch("/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: ttsAbortController.signal,
        body: JSON.stringify({
          text: rawText,
          session_id: state.activeSessionId,
          language_pref: getActiveCoachLanguage(),
          voice_gender: state.profile?.voice_gender || "female",
          speed: state.voiceRate || 1.0,
        }),
      });
      if (reqId !== latestTtsRequestId) return;
      if (!resp.ok) throw new Error("TTS failed");
      ttsEngine = resp.headers.get("X-TTS-Engine") || "unknown";
      const fallbackReason = resp.headers.get("X-TTS-Fallback-Reason") || "";
      const blob = await resp.blob();
      if (reqId !== latestTtsRequestId) return;

      if (state.telemetryOn) {
        console.info(`[BhashaCoach TTS] engine=${ttsEngine}, lang=${getActiveCoachLanguage()}, type=${blob.type}, size=${blob.size}B${fallbackReason ? `, fallback=${fallbackReason}` : ""}`);
      }
      blobUrl = URL.createObjectURL(blob);
      ttsBlobCache.set(cacheKey, blobUrl);
      if (ttsBlobCache.size > 32) {
        const oldestKey = ttsBlobCache.keys().next().value;
        const oldestUrl = ttsBlobCache.get(oldestKey);
        ttsBlobCache.delete(oldestKey);
        if (oldestUrl && oldestUrl !== blobUrl) URL.revokeObjectURL(oldestUrl);
      }
    } catch (err) {
      if (err?.name === "AbortError" || reqId !== latestTtsRequestId) return;
      if (btnEl && activeReplayBtn === btnEl) {
        btnEl.textContent = "🔊 Listen";
        btnEl.classList.remove("playing");
        activeReplayBtn = null;
      }
      if (callbacks.onEnd) callbacks.onEnd();
      showToast("Voice unavailable right now", "error");
      return;
    }
  }

  if (reqId !== latestTtsRequestId) return;
  activeAudioUrl = blobUrl;
  sharedAudio.src = blobUrl;
  sharedAudio.onplay = () => {
    if (reqId !== latestTtsRequestId) return;
    if (btnEl) btnEl.textContent = "🔊 Playing";
    if (callbacks.onStart) callbacks.onStart(ttsEngine);
  };
  sharedAudio.onended = () => {
    if (reqId !== latestTtsRequestId) return;
    if (btnEl) {
      btnEl.textContent = "🔊 Listen";
      btnEl.classList.remove("playing");
    }
    if (activeReplayBtn === btnEl) activeReplayBtn = null;
    if (callbacks.onEnd) callbacks.onEnd();
  };
  sharedAudio.onerror = () => {
    if (reqId !== latestTtsRequestId) return;
    if (btnEl) {
      btnEl.textContent = "🔊 Listen";
      btnEl.classList.remove("playing");
    }
    if (activeReplayBtn === btnEl) activeReplayBtn = null;
    if (callbacks.onEnd) callbacks.onEnd();
  };

  try {
    await sharedAudio.play();
  } catch (_) {
    // Browser autoplay blocked: keep blobUrl cached so tapping Listen or the toast plays in 0ms
    if (btnEl) {
      btnEl.textContent = "🔊 Listen";
      btnEl.classList.remove("playing");
    }
    if (activeReplayBtn === btnEl) activeReplayBtn = null;
    if (callbacks.onEnd) callbacks.onEnd();
    showToast("Tap 🔊 to hear reply", "amber", () => {
      unlockAudioPlayback();
      playNeuralTTS(rawText, btnEl, callbacks);
    });
  }
}

// Quick Mic & Voice Call Mode
async function toggleQuickMic() {
  unlockAudioPlayback();
  const micBtn = document.getElementById("micBtn");
  if (!quickRecording) {
    if (!navigator.mediaDevices?.getUserMedia) {
      showToast("Microphone not supported in this browser", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      quickRecorder = new MediaRecorder(stream);
      quickChunks = [];
      quickRecorder.ondataavailable = (e) => { if (e.data.size > 0) quickChunks.push(e.data); };
      quickRecorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(quickChunks, { type: "audio/webm" });
        await uploadVoiceBlob(blob, false);
      };
      quickRecorder.start();
      quickRecording = true;
      micBtn.classList.add("recording");
    } catch (_) {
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
  fd.append("language_pref", getActiveCoachLanguage());
  if (state.activeSessionId) fd.append("session_id", state.activeSessionId);
  fd.append("topic", state.activeSession?.topic || state.profile?.goal || "general");
  fd.append("audio", blob, "voice.webm");

  if (!isCallMode) {
    appendChatBubble("user", "🎙️ Voice note sent...");
    appendTypingIndicator();
  } else {
    setVoiceOverlayState("thinking", "Thinking...", "Transcribing & generating reply");
  }

  try {
    const resp = await apiFetch("/voice", { method: "POST", body: fd });
    const data = await resp.json();
    if (!isCallMode) removeTypingIndicator();
    if (!resp.ok) throw new Error(data.detail || "Voice processing failed");

    if (data.session_id) {
      saveActiveSessionId(data.session_id);
      if (state.activeSession && data.session_title) {
        state.activeSession.title = data.session_title;
      }
    }

    const replyText = data.reply || "";
    if (!isCallMode) {
      const display = data.transcript ? `(Heard: "${data.transcript}")\n\n${replyText}` : replyText;
      const { listenBtn } = appendChatBubble("assistant", display, data);
      applyTurnStateUpdate(data, data.transcript || "Voice note");
      if (state.autoVoice && !state.voiceModeOpen) {
        playNeuralTTS(replyText, listenBtn);
      }
    } else {
      if (data.transcript) {
        document.getElementById("voiceTranscriptText").textContent = data.transcript;
        document.getElementById("voiceTranscriptBox").classList.remove("hidden");
      }
      document.getElementById("voiceReplyText").textContent = replyText.replace(/[*_`#>~]/g, "");
      document.getElementById("voiceReplyBox").classList.remove("hidden");
      applyTurnStateUpdate(data, data.transcript || "Voice call");

      playNeuralTTS(replyText, null, {
        onLoading: () => setVoiceOverlayState("thinking", "Generating Voice...", "Synthesizing conversational Indian voice"),
        onStart: (engine) => setVoiceOverlayState(
          "speaking",
          "Speaking...",
          state.telemetryOn && engine ? `Engine: ${engine} • Tap Stop Speaking to interrupt` : "Tap Stop Speaking to interrupt"
        ),
        onEnd: () => setVoiceOverlayState("idle", "Tap mic to speak", "Your turn to reply"),
      });
    }
  } catch (err) {
    if (!isCallMode) removeTypingIndicator();
    showToast(err.message, "error");
    if (isCallMode) setVoiceOverlayState("idle", "Tap mic to speak", err.message);
  }
}

function openVoiceMode() {
  unlockAudioPlayback();
  state.voiceModeOpen = true;
  stopSpeaking();
  document.getElementById("voiceOverlay").classList.remove("hidden");
  document.getElementById("voiceTranscriptBox").classList.add("hidden");
  document.getElementById("voiceReplyBox").classList.add("hidden");
  setVoiceOverlayState("idle", "Tap mic to speak", "Speak naturally in your chosen language");
}

function closeVoiceMode() {
  if (state.voiceState === "listening" && callRecorder) callRecorder.stop();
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
  unlockAudioPlayback();
  if (state.voiceState === "speaking") stopSpeaking();
  if (state.voiceState !== "listening") {
    if (!navigator.mediaDevices?.getUserMedia) {
      showToast("Microphone not supported in this browser", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      callRecorder = new MediaRecorder(stream);
      callChunks = [];
      callRecorder.ondataavailable = (e) => { if (e.data.size > 0) callChunks.push(e.data); };
      callRecorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        if (!state.voiceModeOpen) return;
        const blob = new Blob(callChunks, { type: "audio/webm" });
        await uploadVoiceBlob(blob, true);
      };
      callRecorder.start();
      setVoiceOverlayState("listening", "Listening...", "Speak now, then tap Stop");
    } catch (_) {
      showToast("Microphone permission denied", "error");
    }
  } else if (callRecorder) {
    callRecorder.stop();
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

async function practiceMistake(concept, exampleError) {
  try {
    await createSession("general", `Mistake Drill: ${concept}`);
  } catch (_) {}
  switchTab("coach");
  await sendChatMessage(`Help me practice and fix my mistake in ${concept}: "${exampleError}"`);
}

async function resolveMistake(mistakeId) {
  try {
    const resp = await apiFetch(`/mistakes/${mistakeId}/resolve`, { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || "Could not resolve mistake");
    if (data.xp_awarded > 0) showToast(`Mistake fixed! +${data.xp_awarded} XP`, "success");
    await loadProfile();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// Settings Drawer & Navigation
function openSettingsDrawer() {
  document.getElementById("settingsModal").classList.remove("hidden");
}

function closeSettingsDrawer() {
  document.getElementById("settingsModal").classList.add("hidden");
}

async function setVoiceGender(gender) {
  await updatePref({ voice_gender: gender });
}

async function deleteActiveSessionFromSettings() {
  if (!state.activeSessionId) {
    closeSettingsDrawer();
    showToast("No active chat to delete", "amber");
    return;
  }
  closeSettingsDrawer();
  await deleteSessionById(state.activeSessionId);
}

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
  if (state.autoVoice) unlockAudioPlayback();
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
  renderAll();
}

function switchTab(tabName) {
  stopSpeaking();
  state.activeTab = tabName;
  const map = {
    home: ["tabHome", "navHome"],
    coach: ["tabCoach", "navCoach"],
    mistakes: ["tabMistakes", "navMistakes"],
  };
  Object.entries(map).forEach(([key, [panelId, navId]]) => {
    const active = key === tabName;
    document.getElementById(panelId).classList.toggle("active", active);
    document.getElementById(navId).classList.toggle("active", active);
  });
  if (state.profile) {
    renderAll();
  }
  if (tabName === "mistakes" && state.accessToken) {
    loadProfile();
  }
}

// Utilities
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

function showToast(message, type = "success", onClick = null) {
  const container = document.getElementById("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  if (typeof onClick === "function") {
    el.style.pointerEvents = "auto";
    el.style.cursor = "pointer";
    el.onclick = () => {
      el.remove();
      onClick();
    };
  }
  container.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}
