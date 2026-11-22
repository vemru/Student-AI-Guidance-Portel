// Student AI Guidance Portal - Frontend Logic
// Safety model: user input renders via textContent; bot answers pass through
// renderMarkdown, which escapes raw HTML first so only tags we generate survive.

const messagesEl = document.getElementById("chat-messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatStatus = document.getElementById("chat-status");
const sendBtn = document.getElementById("send-btn");

const pLevel = document.getElementById("p-level");
const pStream = document.getElementById("p-stream") || document.getElementById("p-field");
const pSemesterOrYear = document.getElementById("p-semester-or-year") || document.getElementById("p-semester_or_year");
const pState = document.getElementById("p-state") || document.getElementById("p-country");
const pCategory = document.getElementById("p-category");
const pGoal = document.getElementById("p-goal");
const pLanguage = document.getElementById("p-language");
const saveProfileBtn = document.getElementById("save-profile-btn");
const clearProfileBtn = document.getElementById("clear-profile-btn");

// Compatibility handles
const pCountry = pState;
const pField = pStream;
const pMarks = document.getElementById("p-marks");
const pBudget = document.getElementById("p-budget");

const profilePanel = document.getElementById("profile-panel");
const profileBackdrop = document.getElementById("profile-backdrop");
const profileToggleBtn = document.getElementById("profile-toggle-btn");
const closeProfileBtn = document.getElementById("close-profile-btn");
const profileChipsSummary = document.getElementById("profile-chips-summary");
const profilePillsBar = document.getElementById("profile-pills-bar");

const sidebar = document.getElementById("sidebar");
const sidebarBackdrop = document.getElementById("sidebar-backdrop");
const sidebarToggleBtn = document.getElementById("sidebar-toggle-btn");
const newChatBtn = document.getElementById("new-chat-btn");
const recentChatsEl = document.getElementById("recent-chats");

const STORAGE_KEY = "student_ai_chats";
const PROFILE_STORAGE_KEY = "student_guidance_profile";
const DEFAULT_PROFILE = {
  level: "",
  stream: "",
  semester_or_year: "",
  state: "",
  category: "",
  goal: "",
  language: "",
  country: "",
  marks: "",
  budget: ""
};

let conversationHistory = [];
let currentChatId = null;
let pendingChatId = null;
let chatStarted = false;
let userScrolledUp = false;
let currentExchangeEl = null;

function loadStoredProfile() {
  try {
    const raw = localStorage.getItem(PROFILE_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_PROFILE };
    const parsed = JSON.parse(raw);
    const profile = { ...DEFAULT_PROFILE };
    if (parsed && typeof parsed === "object") {
      for (const k of Object.keys(DEFAULT_PROFILE)) {
        if (parsed[k] !== undefined && parsed[k] !== null) {
          profile[k] = String(parsed[k]).trim();
        }
      }
      if (!profile.stream && (parsed.field || parsed.stream)) {
        profile.stream = String(parsed.field || parsed.stream).trim();
      }
    }
    return profile;
  } catch (err) {
    return { ...DEFAULT_PROFILE };
  }
}

function saveStoredProfile(profile) {
  try {
    localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(profile));
  } catch (err) {}
}

let currentProfile = loadStoredProfile();

function getChatInner() {
  let inner = document.getElementById("chat-inner");
  if (!inner) {
    inner = document.createElement("div");
    inner.id = "chat-inner";
    inner.className = "chat-inner";
    if (messagesEl) messagesEl.appendChild(inner);
  }
  return inner;
}

// Track scroll to preserve user position during animation
if (messagesEl) {
  messagesEl.addEventListener("scroll", () => {
    const atBottom = messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight < 40;
    userScrolledUp = !atBottom;
  });
}

// Bot avatar (decorative circle crop)
const BOT_AVATAR = '<img class="bot-avatar-img" src="/static/img/avatar-2.webp" alt="" width="32" height="32">';

// ---- Profile Management ----

function syncInputsWithProfile() {
  if (pLevel) pLevel.value = currentProfile.level || "";
  if (pStream) pStream.value = currentProfile.stream || "";
  if (pSemesterOrYear) pSemesterOrYear.value = currentProfile.semester_or_year || "";
  if (pState) pState.value = currentProfile.state || currentProfile.country || "";
  if (pCategory) pCategory.value = currentProfile.category || "";
  if (pGoal) pGoal.value = currentProfile.goal || "";
  if (pLanguage) pLanguage.value = currentProfile.language || "";
}

function getProfileFromInputs() {
  const location = (pState && pState.value.trim()) || "";
  return {
    ...currentProfile,
    level: (pLevel && pLevel.value.trim()) || "",
    stream: (pStream && pStream.value.trim()) || "",
    semester_or_year: (pSemesterOrYear && pSemesterOrYear.value.trim()) || "",
    state: location,
    country: location === (currentProfile.state || currentProfile.country) ? currentProfile.country : "",
    category: (pCategory && pCategory.value.trim()) || "",
    goal: (pGoal && pGoal.value.trim()) || "",
    language: (pLanguage && pLanguage.value.trim()) || ""
  };
}

function getProfile() {
  return { ...currentProfile };
}

let pillPulseTimers = [];

function renderProfilePills(autoUpdatedFields = []) {
  const container = document.getElementById("profile-chips-summary") || document.getElementById("profile-pills-bar");
  if (!container) return;

  pillPulseTimers.forEach((t) => clearTimeout(t));
  pillPulseTimers = [];

  container.innerHTML = "";

  const normalizedAuto = (Array.isArray(autoUpdatedFields) ? autoUpdatedFields : [])
    .map((f) => {
      const s = String(f).toLowerCase();
      if (s === "field") return "stream";
      if (s === "country") return "state";
      return s;
    });

  const fieldKeys = [
    "level",
    "stream",
    "semester_or_year",
    "state",
    "category",
    "goal",
    "language"
  ];

  const displayedProfile = { ...currentProfile, state: currentProfile.state || currentProfile.country };
  const activeFields = fieldKeys.filter((key) => {
    const val = displayedProfile[key];
    return typeof val === "string" && val.trim().length > 0;
  });

  if (activeFields.length === 0) {
    const placeholder = document.createElement("span");
    placeholder.className = "profile-pills-placeholder";
    placeholder.textContent = "No profile set (optional)";
    container.appendChild(placeholder);
    return;
  }

  activeFields.forEach((key) => {
    const val = displayedProfile[key].trim();
    const pill = document.createElement("span");
    pill.className = "profile-pill";
    pill.setAttribute("data-field", key);

    const textSpan = document.createElement("span");
    textSpan.className = "pill-text";
    textSpan.textContent = val; // strictly textContent for XSS safety
    pill.appendChild(textSpan);

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "pill-remove-btn";
    removeBtn.setAttribute("aria-label", `Remove ${key}`);
    removeBtn.textContent = "\u00d7"; // '×'
    removeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      clearProfileField(key);
    });
    pill.appendChild(removeBtn);

    if (normalizedAuto.includes(key)) {
      pill.classList.add("pill-updated");
      const timer = setTimeout(() => {
        pill.classList.remove("pill-updated");
      }, 2500);
      pillPulseTimers.push(timer);
    }

    container.appendChild(pill);
  });
}

const renderProfileChips = renderProfilePills;

function clearProfileField(key) {
  if (key in currentProfile) {
    currentProfile[key] = "";
  }
  if (key === "stream") currentProfile.field = "";
  if (key === "state") currentProfile.country = "";
  saveStoredProfile(currentProfile);
  syncInputsWithProfile();
  renderProfilePills();
}

function clearAllProfile() {
  for (const k of Object.keys(DEFAULT_PROFILE)) {
    currentProfile[k] = "";
  }
  currentProfile.field = "";
  currentProfile.country = "";
  saveStoredProfile(currentProfile);
  syncInputsWithProfile();
  renderProfilePills();
  setStatus("Profile cleared.");
  setTimeout(() => setStatus(""), 2000);
}

function updateProfileUI(update, triggerPulse = true) {
  if (!update || typeof update !== "object") return;
  const changedKeys = [];

  for (const [rawKey, rawVal] of Object.entries(update)) {
    if (typeof rawVal === "string") {
      const val = rawVal.trim();
      const key = rawKey === "field" ? "stream" : rawKey;

      if (val && currentProfile[key] !== val) {
        currentProfile[key] = val;
        changedKeys.push(key);
      }
    }
  }

  saveStoredProfile(currentProfile);
  syncInputsWithProfile();
  renderProfilePills(triggerPulse ? changedKeys : []);
}

// Global window helpers for testing and verification
window.currentProfile = currentProfile;
window.getProfile = getProfile;
window.renderProfilePills = renderProfilePills;
window.renderProfileChips = renderProfilePills;
window.clearProfileField = clearProfileField;
window.clearAllProfile = clearAllProfile;
window.updateProfileUI = updateProfileUI;
window.saveStoredProfile = saveStoredProfile;
window.loadStoredProfile = loadStoredProfile;

function openProfile() {
  if (profilePanel && profileBackdrop) {
    profilePanel.classList.add("panel-open");
    profileBackdrop.classList.add("backdrop-open");
  }
}

function closeProfile() {
  if (profilePanel && profileBackdrop) {
    profilePanel.classList.remove("panel-open");
    profileBackdrop.classList.remove("backdrop-open");
  }
}

if (profileToggleBtn) profileToggleBtn.addEventListener("click", openProfile);
if (closeProfileBtn) closeProfileBtn.addEventListener("click", closeProfile);
if (profileBackdrop) profileBackdrop.addEventListener("click", closeProfile);

// Mobile sidebar drawer
function openSidebar() {
  if (sidebar && sidebarBackdrop) {
    sidebar.classList.add("sidebar-open");
    sidebarBackdrop.classList.add("backdrop-open");
  }
}

function closeSidebar() {
  if (sidebar && sidebarBackdrop) {
    sidebar.classList.remove("sidebar-open");
    sidebarBackdrop.classList.remove("backdrop-open");
  }
}

if (sidebarToggleBtn) sidebarToggleBtn.addEventListener("click", openSidebar);
if (sidebarBackdrop) sidebarBackdrop.addEventListener("click", closeSidebar);

// Close modals on Esc key
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeProfile();
    closeSidebar();
  }
});

// ---- Text Normalization (U+202F, U+2011, zero-width chars, unit/citation gaps) ----

function normalizeText(text) {
  if (!text) return "";
  let s = String(text);

  // 1. Delete zero-width characters (U+200B to U+200D, U+2060, U+FEFF)
  s = s.replace(/[\u200B-\u200D\u2060\uFEFF]/g, "");

  // 2. Turn special spaces into a normal space:
  // narrow no-break space (U+202F), thin/hair/figure/punct spaces (U+2000-U+200A), no-break space (U+00A0)
  s = s.replace(/[\u00A0\u2000-\u200A\u202F]/g, " ");

  // 3. Turn non-breaking hyphens (U+2011) into standard hyphen
  s = s.replace(/\u2011/g, "-");

  // 4. Fix odd gaps inside numbers, units, currency, ordinals, percentages:
  s = s.replace(/(\d+)\s+%/g, "$1%");
  s = s.replace(/(\d+)\s+(th|st|nd|rd)\b/gi, "$1$2");
  s = s.replace(/\s*k\s*\/\s*yr\b/gi, "k/yr");
  s = s.replace(/(\d+)\s*-\s*([a-zA-Z]+)/g, "$1-$2");
  s = s.replace(/≤\s+/g, "≤");
  s = s.replace(/₹\s+(\d)/g, "₹$1");

  // 5. Clean up citation pill formatting:
  s = s.replace(/\[\s*(\d+)\s*\]/g, "[$1]");
  s = s.replace(/\[\s*(\d+)(?:\s*,\s*(\d+))+\s*\]/g, (match) => {
    const nums = match.match(/\d+/g);
    return nums ? nums.map((n) => `[${n}]`).join("") : match;
  });
  s = s.replace(/(\[\d+\])\s+(\[\d+\])/g, "$1$2");
  s = s.replace(/(\[\d+\])\s+([.,;:!?])/g, "$1$2");

  return s;
}

// ---- Safe markdown (escape-first) — headings, bold/italic, lists, tables, <br>, citation pills ----

function escapeMd(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function renderInline(md) {
  let s = md;
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  // Citations like [1], [6] become small tight pills with data-cite attribute
  s = s.replace(/\[(\d+)\]/g, '<span class="citation-pill" data-cite="$1">[$1]</span>');
  return s;
}

function mdCells(line) {
  return line.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map((c) => c.trim());
}

function isMdTableSep(line) {
  const cells = mdCells(line);
  return cells.some((c) => /-/.test(c)) && cells.every((c) => c === "" || /^:?-+:?$/.test(c));
}

function renderMarkdown(text) {
  const normalized = normalizeText(text);
  const src = escapeMd(normalized);
  const lines = src.split("\n");
  const out = [];
  let i = 0;

  const cleanCell = (c) => renderInline(c.replace(/&lt;br\s*\/?&gt;/gi, "<br>"));
  const para = (ls) => "<p>" + ls.map((l) => renderInline(l.replace(/&lt;br\s*\/?&gt;/gi, "<br>"))).join("<br>") + "</p>";

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    if (/^\s*---+\s*$/.test(line)) {
      out.push("<hr>");
      i++;
      continue;
    }
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      const lvl = Math.min(Math.max(h[1].length, 2), 4);
      out.push("<h" + lvl + ">" + renderInline(h[2]) + "</h" + lvl + ">");
      i++;
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && isMdTableSep(lines[i + 1])) {
      const head = mdCells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        rows.push(mdCells(lines[i]));
        i++;
      }
      const ths = head.map((c) => "<th>" + cleanCell(c) + "</th>").join("");
      const trs = rows
        .map((r) => "<tr>" + r.map((c) => "<td>" + cleanCell(c) + "</td>").join("") + "</tr>")
        .join("");
      out.push('<div class="md-table-wrap"><table><thead><tr>' + ths + "</tr></thead><tbody>" + trs + "</tbody></table></div>");
      continue;
    }
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const ordered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (bullet || ordered) {
      const tag = bullet ? "ul" : "ol";
      const re = bullet ? /^\s*[-*•]\s+(.*)$/ : /^\s*\d+[.)]\s+(.*)$/;
      const items = [];
      while (i < lines.length) {
        const m = lines[i].match(re);
        if (!m) break;
        items.push("<li>" + renderInline(m[1].replace(/&lt;br\s*\/?&gt;/gi, "<br>")) + "</li>");
        i++;
      }
      out.push("<" + tag + ">" + items.join("") + "</" + tag + ">");
      continue;
    }
    const buf = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*---+\s*$/.test(lines[i]) &&
      !/^#{1,6}\s/.test(lines[i]) &&
      !/^\s*[-*•]\s/.test(lines[i]) &&
      !/^\s*\d+[.)]\s/.test(lines[i]) &&
      !(lines[i].includes("|") && lines[i + 1] && isMdTableSep(lines[i + 1]))
    ) {
      buf.push(lines[i]);
      i++;
    }
    out.push(para(buf));
  }
  return out.join("\n");
}

// ---- UI Chat Activation ----
// The composer (#chat-form) lives inside #empty-state on the home screen and
// moves to .main (direct child) when chat starts; empty-state then hides.

function activateChat() {
  if (!chatStarted) {
    chatStarted = true;
    document.body.classList.add("chat-active");
  }
  const form = document.getElementById("chat-form");
  const main = document.querySelector(".main-wrapper") || document.querySelector(".main");
  if (form && main && form.parentElement !== main) {
    main.appendChild(form);
  }
}

function deactivateChat() {
  chatStarted = false;
  document.body.classList.remove("chat-active");
  const form = document.getElementById("chat-form");
  const empty = document.getElementById("empty-state");
  if (form && empty && form.parentElement !== empty) {
    empty.appendChild(form);
  }
}

function showThinkingIndicator() {
  removeThinkingIndicator();
  const inner = getChatInner();

  if (!currentExchangeEl) {
    const exchange = document.createElement("div");
    exchange.className = "chat-exchange";
    const mainCol = document.createElement("div");
    mainCol.className = "exchange-main";
    const railCol = document.createElement("aside");
    railCol.className = "exchange-rail";
    exchange.appendChild(mainCol);
    exchange.appendChild(railCol);
    inner.appendChild(exchange);
    currentExchangeEl = exchange;
  }

  const mainCol = currentExchangeEl.querySelector(".exchange-main");
  const ind = document.createElement("div");
  ind.id = "thinking-indicator";
  ind.className = "message bot-message thinking-message";

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";

  const header = document.createElement("div");
  header.className = "bot-header";
  header.innerHTML = `
    <div class="bot-avatar">${BOT_AVATAR}</div>
    <span class="bot-name">Guidance Counselor</span>
  `;

  const content = document.createElement("div");
  content.className = "thinking-content";
  content.innerHTML = `
    <div class="thinking-dots"><span></span><span></span><span></span></div>
    <span class="thinking-text">Looking through sources...</span>
  `;

  bubble.appendChild(header);
  bubble.appendChild(content);
  ind.appendChild(bubble);
  mainCol.appendChild(ind);

  if (messagesEl) {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }
}

function removeThinkingIndicator() {
  const el = document.getElementById("thinking-indicator");
  if (el) el.remove();
}

function appendMessage(role, text, sources, animate = true) {
  const inner = getChatInner();

  if (role === "user") {
    const exchange = document.createElement("div");
    exchange.className = "chat-exchange";

    const mainCol = document.createElement("div");
    mainCol.className = "exchange-main";

    const railCol = document.createElement("aside");
    railCol.className = "exchange-rail";

    exchange.appendChild(mainCol);
    exchange.appendChild(railCol);

    const msgDiv = document.createElement("div");
    msgDiv.className = "message user-message";
    const bubbleDiv = document.createElement("div");
    bubbleDiv.className = "msg-bubble";
    const p = document.createElement("p");
    p.textContent = text;
    bubbleDiv.appendChild(p);
    msgDiv.appendChild(bubbleDiv);
    mainCol.appendChild(msgDiv);

    inner.appendChild(exchange);
    currentExchangeEl = exchange;
  } else {
    // role === "bot"
    let exchange = currentExchangeEl;
    if (!exchange) {
      exchange = document.createElement("div");
      exchange.className = "chat-exchange";
      const mainCol = document.createElement("div");
      mainCol.className = "exchange-main";
      const railCol = document.createElement("aside");
      railCol.className = "exchange-rail";
      exchange.appendChild(mainCol);
      exchange.appendChild(railCol);
      inner.appendChild(exchange);
      currentExchangeEl = exchange;
    }

    const mainCol = exchange.querySelector(".exchange-main");
    const railCol = exchange.querySelector(".exchange-rail");

    const msgDiv = document.createElement("div");
    msgDiv.className = "message bot-message";

    const bubbleDiv = document.createElement("div");
    bubbleDiv.className = "msg-bubble";

    const header = document.createElement("div");
    header.className = "bot-header";
    header.innerHTML = `
      <div class="bot-avatar">${BOT_AVATAR}</div>
      <span class="bot-name">Guidance Counselor</span>
    `;
    bubbleDiv.appendChild(header);

    const body = document.createElement("div");
    body.className = "md-body";
    body.innerHTML = renderMarkdown(text);
    bubbleDiv.appendChild(body);
    msgDiv.appendChild(bubbleDiv);
    mainCol.appendChild(msgDiv);

    let sourcesDiv = null;
    if (sources && sources.length > 0) {
      sourcesDiv = document.createElement("div");
      sourcesDiv.className = "sources-container";

      const titleEl = document.createElement("div");
      titleEl.className = "sources-title";
      titleEl.textContent = "Sources";
      sourcesDiv.appendChild(titleEl);

      sources.forEach((s, idx) => {
        const itemEl = document.createElement("div");
        itemEl.className = "source-item";
        itemEl.setAttribute("data-source-id", String(idx + 1));

        const headerRow = document.createElement("div");
        headerRow.className = "source-item-header";

        const numPill = document.createElement("span");
        numPill.className = "source-num-pill";
        numPill.textContent = String(idx + 1);
        headerRow.appendChild(numPill);

        const badge = document.createElement("span");
        const labelType = (s.label || "other").toLowerCase();
        badge.className = `source-badge badge-${labelType}`;
        badge.textContent = s.label || "OTHER";
        headerRow.appendChild(badge);

        itemEl.appendChild(headerRow);

        const link = document.createElement("a");
        link.className = "source-link";
        link.href = s.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = s.title || s.url;
        itemEl.appendChild(link);

        if (s.date) {
          const dateEl = document.createElement("span");
          dateEl.className = "source-date";
          dateEl.textContent = `${s.date}`;
          itemEl.appendChild(dateEl);
        }

        sourcesDiv.appendChild(itemEl);
      });

      railCol.appendChild(sourcesDiv);

      // Connect hover highlight from citation pills in answer card to matching source row
      body.querySelectorAll(".citation-pill").forEach((pill) => {
        const num = pill.getAttribute("data-cite");
        pill.addEventListener("mouseenter", () => {
          const match = railCol.querySelector(`.source-item[data-source-id="${num}"]`);
          if (match) match.classList.add("source-item-active");
        });
        pill.addEventListener("mouseleave", () => {
          const match = railCol.querySelector(`.source-item[data-source-id="${num}"]`);
          if (match) match.classList.remove("source-item-active");
        });
      });
    }

    // Staggered reveal animation
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (animate && !prefersReducedMotion) {
      const blocks = Array.from(body.querySelectorAll("p, h2, h3, h4, h5, h6, li, .md-table-wrap, hr"));
      if (sourcesDiv) blocks.push(sourcesDiv);

      const count = blocks.length;
      if (count > 0) {
        const stagger = Math.max(25, Math.min(90, Math.floor(2200 / count)));
        blocks.forEach((el, idx) => {
          el.classList.add("reveal-block");
          setTimeout(() => {
            el.classList.add("revealed");
            if (!userScrolledUp && messagesEl) {
              messagesEl.scrollTop = messagesEl.scrollHeight;
            }
          }, idx * stagger);
        });
      }
    }

    // Start a new exchange container for next turn
    currentExchangeEl = null;
  }

  if (!userScrolledUp && messagesEl) {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }
}

function setStatus(text, isError = false) {
  if (!text) {
    chatStatus.style.display = "none";
    chatStatus.textContent = "";
    chatStatus.classList.remove("status-error");
    return;
  }
  chatStatus.style.display = "block";
  chatStatus.textContent = text;
  if (isError) {
    chatStatus.classList.add("status-error");
  } else {
    chatStatus.classList.remove("status-error");
  }
}

// ---- Client-Side Chat History (localStorage) ----

function formatChatDate(timestamp) {
  if (!timestamp) return "Today";
  const date = new Date(timestamp);
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return "Today";
  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function loadChats() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch (err) {
    return [];
  }
}

function saveChat(chat) {
  try {
    const chats = loadChats();
    const idx = chats.findIndex((c) => c.id === chat.id);
    if (idx >= 0) {
      chats[idx] = chat;
    } else {
      chats.unshift(chat);
    }
    // Sort newest first
    chats.sort((a, b) => b.updatedAt - a.updatedAt);
    // Keep at most 30 chats
    const trimmed = chats.slice(0, 30);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
    renderHistory();
  } catch (err) {
    // Fail silently on quota or storage errors
  }
}

function renderHistory() {
  if (!recentChatsEl) return;
  recentChatsEl.innerHTML = "";
  const chats = loadChats();

  if (chats.length === 0) {
    const empty = document.createElement("div");
    empty.className = "no-chats";
    empty.textContent = "No chats yet";
    recentChatsEl.appendChild(empty);
    return;
  }

  chats.forEach((chat) => {
    const item = document.createElement("div");
    item.className = "recent-chat-item";
    if (chat.id === currentChatId) {
      item.classList.add("active");
    }

    const textWrap = document.createElement("div");
    textWrap.className = "recent-chat-text";

    const titleSpan = document.createElement("span");
    titleSpan.className = "recent-chat-title";
    titleSpan.textContent = chat.title || "Conversation";
    textWrap.appendChild(titleSpan);

    const dateSpan = document.createElement("span");
    dateSpan.className = "recent-chat-date";
    dateSpan.textContent = formatChatDate(chat.updatedAt);
    textWrap.appendChild(dateSpan);

    item.appendChild(textWrap);

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "recent-chat-delete-btn";
    delBtn.title = "Delete chat";
    delBtn.setAttribute("aria-label", "Delete chat");
    delBtn.textContent = "✕";
    delBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      deleteChat(chat.id);
    });
    item.appendChild(delBtn);

    item.addEventListener("click", () => {
      openChat(chat.id);
      closeSidebar();
    });

    recentChatsEl.appendChild(item);
  });
}

function openChat(id) {
  const chats = loadChats();
  const chat = chats.find((c) => c.id === id);
  if (!chat) return;

  currentChatId = chat.id;
  conversationHistory = [];
  currentExchangeEl = null;
  const inner = getChatInner();
  inner.innerHTML = "";
  activateChat();

  if (chat.profile) {
    updateProfileUI(chat.profile, false);
  }

  // Load messages without animation (instant)
  if (Array.isArray(chat.messages)) {
    chat.messages.forEach((m) => {
      appendMessage(m.role, m.text, m.sources, false);
      const apiRole = m.role === "user" ? "user" : "assistant";
      conversationHistory.push({ role: apiRole, content: m.text, sources: m.sources });
    });
  }

  renderHistory();
}

function deleteChat(id) {
  if (pendingChatId === id) pendingChatId = null;
  try {
    let chats = loadChats();
    chats = chats.filter((c) => c.id !== id);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(chats));

    if (currentChatId === id) {
      startNewChat();
    } else {
      renderHistory();
    }
  } catch (err) {
    // Fail gracefully
  }
}

function startNewChat() {
  currentChatId = "chat_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6);
  conversationHistory = [];
  currentExchangeEl = null;
  const inner = getChatInner();
  inner.innerHTML = "";
  deactivateChat();
  setStatus("");
  renderHistory();
  if (chatInput) chatInput.focus();
}

if (newChatBtn) {
  newChatBtn.addEventListener("click", () => {
    startNewChat();
    closeSidebar();
  });
}

// ---- Send Message & Backend Communication ----

async function sendMessage(e) {
  if (e) e.preventDefault();
  const text = chatInput.value.trim();
  if (!text || sendBtn.disabled || !currentChatId) return;

  activateChat();
  const chatId = currentChatId;
  pendingChatId = chatId;
  const userMessage = { role: "user", content: text };
  chatInput.value = "";
  appendMessage("user", text);
  conversationHistory = [...conversationHistory, userMessage].slice(-20);
  const history = conversationHistory;
  const profile = getProfile();
  showThinkingIndicator();
  sendBtn.disabled = true;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: history.map(({ role, content }) => ({ role, content })),
        profile: { ...profile, country: profile.country || profile.state || null, field: profile.stream || null },
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : "Server communication error");
    }

    const data = await res.json();
    if (pendingChatId !== chatId) return;
    history.push({ role: "assistant", content: data.answer, sources: data.sources });

    const active = currentChatId === chatId;
    const patch = Object.fromEntries(Object.entries(data.profile_update || {}).filter(([key]) =>
      currentProfile[key === "field" ? "stream" : key] === profile[key === "field" ? "stream" : key]));
    for (const key of data.auto_updated_fields || []) {
      if (currentProfile[key] === profile[key] && !(key in patch)) {
        patch[key] = data.profile?.[key];
      }
    }
    if (active) {
      removeThinkingIndicator();
      setStatus("");
      if (conversationHistory !== history) appendMessage("user", text);
      conversationHistory = history;
      appendMessage("bot", data.answer, data.sources, true);
      updateProfileUI(patch);
    }

    const existing = loadChats().find((chat) => chat.id === chatId);
    const firstUserMsg = history.find((message) => message.role === "user");
    saveChat({
      id: chatId,
      title: existing?.title || firstUserMsg.content.trim(),
      updatedAt: Date.now(),
      messages: history.map(({ role, content, sources }) => ({
        role: role === "user" ? "user" : "bot",
        text: content,
        sources,
      })),
      profile: active ? getProfile() : { ...profile, ...data.profile },
    });
  } catch (err) {
    if (currentChatId === chatId) {
      removeThinkingIndicator();
      setStatus(`Error: ${err.message}. Please try again.`, true);
    }
  } finally {
    pendingChatId = null;
    sendBtn.disabled = false;
    if (currentChatId === chatId) chatInput.focus();
  }
}

if (chatForm) chatForm.addEventListener("submit", sendMessage);

if (chatInput) {
  chatInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });
}

if (saveProfileBtn) {
  saveProfileBtn.addEventListener("click", () => {
    currentProfile = getProfileFromInputs();
    saveStoredProfile(currentProfile);
    renderProfilePills();
    setStatus("Profile updated locally.");
    setTimeout(() => setStatus(""), 2000);
    closeProfile();
  });
}

if (clearProfileBtn) {
  clearProfileBtn.addEventListener("click", clearAllProfile);
}

const profileForm = document.getElementById("profile-form");
if (profileForm) {
  profileForm.addEventListener("input", () => {
    currentProfile = getProfileFromInputs();
    saveStoredProfile(currentProfile);
    renderProfilePills();
  });
}

document.addEventListener("DOMContentLoaded", () => {
  currentChatId = "chat_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6);
  currentProfile = loadStoredProfile();
  syncInputsWithProfile();
  renderProfilePills();
  renderHistory();
});
