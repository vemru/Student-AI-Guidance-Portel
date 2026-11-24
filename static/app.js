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
  language: ""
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
      if (!profile.state && (parsed.country || parsed.state)) {
        profile.state = String(parsed.country || parsed.state).trim();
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
const BOT_AVATAR = '<img class="bot-avatar-img" src="/static/img/guidance-book.svg" alt="" width="32" height="32">';

// ---- Profile Management ----

function syncInputsWithProfile() {
  if (pLevel) pLevel.value = currentProfile.level || "";
  if (pStream) pStream.value = currentProfile.stream || "";
  if (pSemesterOrYear) pSemesterOrYear.value = currentProfile.semester_or_year || "";
  if (pState) pState.value = currentProfile.state || "";
  if (pCategory) pCategory.value = currentProfile.category || "";
  if (pGoal) pGoal.value = currentProfile.goal || "";
  if (pLanguage) pLanguage.value = currentProfile.language || "";
}

function getProfileFromInputs() {
  return {
    level: (pLevel && pLevel.value.trim()) || "",
    stream: (pStream && pStream.value.trim()) || "",
    semester_or_year: (pSemesterOrYear && pSemesterOrYear.value.trim()) || "",
    state: (pState && pState.value.trim()) || "",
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

  const activeFields = fieldKeys.filter((key) => {
    const val = currentProfile[key];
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
    const val = currentProfile[key].trim();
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
      let key = rawKey;
      if (key === "field") key = "stream";
      if (key === "country") key = "state";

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
    profileToggleBtn?.setAttribute("aria-expanded", "true");
    closeProfileBtn?.focus();
  }
}

function closeProfile() {
  if (profilePanel && profileBackdrop) {
    if (profilePanel.contains(document.activeElement)) profileToggleBtn?.focus();
    profileToggleBtn?.setAttribute("aria-expanded", "false");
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
    sidebarToggleBtn?.setAttribute("aria-expanded", "true");
    newChatBtn?.focus();
  }
}

function closeSidebar() {
  if (sidebar && sidebarBackdrop) {
    if (sidebar.classList.contains("sidebar-open") && sidebar.contains(document.activeElement)) {
      sidebarToggleBtn?.focus();
    }
    sidebarToggleBtn?.setAttribute("aria-expanded", "false");
    sidebar.classList.remove("sidebar-open");
    sidebarBackdrop.classList.remove("backdrop-open");
  }
}

if (sidebarToggleBtn) sidebarToggleBtn.addEventListener("click", () => {
  if (sidebar?.classList.contains("sidebar-open")) closeSidebar();
  else openSidebar();
});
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
      sourcesDiv = document.createElement("details");
      sourcesDiv.className = "sources-container";

      const titleEl = document.createElement("summary");
      titleEl.className = "sources-title";
      titleEl.textContent = "Sources (" + sources.length + ")";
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

      bubbleDiv.appendChild(sourcesDiv);
      sourcesDiv.addEventListener("mouseenter", () => {
        if (window.matchMedia("(hover: hover)").matches) sourcesDiv.open = true;
      });
      sourcesDiv.addEventListener("mouseleave", () => {
        if (window.matchMedia("(hover: hover)").matches &&
            !sourcesDiv.contains(document.activeElement)) sourcesDiv.open = false;
      });
      sourcesDiv.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
          sourcesDiv.open = false;
          titleEl.focus();
        }
      });

      // Connect hover highlight from citation pills in answer card to matching source row
      body.querySelectorAll(".citation-pill").forEach((pill) => {
        const num = pill.getAttribute("data-cite");
        pill.tabIndex = 0;
        pill.setAttribute("role", "button");
        pill.setAttribute("aria-label", "Show source " + num);
        const showSource = () => {
          sourcesDiv.open = true;
          sourcesDiv.querySelectorAll(".source-item-active").forEach(item => item.classList.remove("source-item-active"));
          const item = sourcesDiv.querySelector(`.source-item[data-source-id="${num}"]`);
          if (item) item.classList.add("source-item-active");
        };
        pill.addEventListener("click", showSource);
        pill.addEventListener("mouseenter", () => {
          if (window.matchMedia("(hover: hover)").matches) showSource();
        });
        pill.addEventListener("keydown", event => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            showSource();
            titleEl.focus();
          }
        });
        pill.addEventListener("mouseenter", () => {
          const match = sourcesDiv.querySelector(`.source-item[data-source-id="${num}"]`);
          if (match) match.classList.add("source-item-active");
        });
        pill.addEventListener("mouseleave", () => {
          const match = sourcesDiv.querySelector(`.source-item[data-source-id="${num}"]`);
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

    const textWrap = document.createElement("button");
    textWrap.type = "button";
    textWrap.className = "recent-chat-text";
    if (chat.id === currentChatId) textWrap.setAttribute("aria-current", "true");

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

    textWrap.addEventListener("click", () => {
      openChat(chat.id);
      closeSidebar();
    });

    recentChatsEl.appendChild(item);
  });
}

function openChat(id) {
  if (id === currentChatId) return;
  const chats = loadChats();
  const chat = chats.find((c) => c.id === id);
  if (!chat) return;

  currentChatId = chat.id;
  conversationHistory = [];
  currentExchangeEl = null;
  const inner = getChatInner();
  inner.innerHTML = "";
  activateChat();
  setStatus("");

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

  if (pendingChatId === id) showThinkingIndicator();
  renderHistory();
}

function deleteChat(id) {
  try {
    let chats = loadChats();
    chats = chats.filter((c) => c.id !== id);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(chats));
    if (pendingChatId === id) pendingChatId = null;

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

function saveConversation(id, messages, profile) {
  const existing = loadChats().find((chat) => chat.id === id);
  const firstUser = messages.find((message) => message.role === "user");
  saveChat({
    id,
    title: existing?.title || firstUser?.content || "Guidance Chat",
    updatedAt: Date.now(),
    messages: messages.map(({ role, content, sources }) => ({
      role: role === "user" ? "user" : "bot",
      text: content,
      sources,
    })),
    profile,
  });
}

async function sendMessage(e) {
  if (e) e.preventDefault();
  if (sendBtn.disabled) return;
  const text = chatInput.value.trim();
  if (!text) return;

  activateChat();

  if (!currentChatId) {
    currentChatId = "chat_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6);
  }

  chatInput.value = "";
  appendMessage("user", text);
  conversationHistory.push({ role: "user", content: text });

  const requestChatId = currentChatId;
  const requestHistory = [...conversationHistory];
  const currentProfileSnapshot = getProfile();
  pendingChatId = requestChatId;
  sendBtn.disabled = true;
  setStatus("");
  showThinkingIndicator();
  saveConversation(requestChatId, requestHistory, currentProfileSnapshot);

  try {
    const profilePayload = {
      ...currentProfileSnapshot,
      country: currentProfileSnapshot.state || currentProfileSnapshot.country || null,
      field: currentProfileSnapshot.stream || currentProfileSnapshot.field || null,
    };

    const payload = {
      message: text,
      messages: requestHistory.slice(-20).map(({ role, content }) => ({ role, content })),
      profile: profilePayload,
    };

    let res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (res.status === 404) {
      res = await fetch("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const msg = typeof err.detail === "string" ? err.detail : (err.detail ? JSON.stringify(err.detail) : "Server communication error");
      throw new Error(msg);
    }

    const data = await res.json();
    if (pendingChatId !== requestChatId) return;
    requestHistory.push({ role: "assistant", content: data.answer, sources: data.sources });
    if (currentChatId !== requestChatId) {
      saveConversation(requestChatId, requestHistory, currentProfileSnapshot);
      return;
    }
    conversationHistory = requestHistory;
    removeThinkingIndicator();
    setStatus("");

    appendMessage("bot", data.answer, data.sources, true);

    const returnedProfile = data.profile || data.profile_update;
    const autoUpdatedFields = Array.isArray(data.auto_updated_fields)
      ? data.auto_updated_fields
      : (data.profile_update ? Object.keys(data.profile_update) : []);

    if (returnedProfile && typeof returnedProfile === "object" && Object.keys(returnedProfile).length > 0) {
      for (const [rawKey, rawVal] of Object.entries(returnedProfile)) {
        if (rawVal !== undefined && rawVal !== null) {
          const val = String(rawVal).trim();
          let key = rawKey;
          if (key === "field") key = "stream";
          if (key === "country") key = "state";
          if (val) {
            currentProfile[key] = val;
          }
        }
      }
      saveStoredProfile(currentProfile);
      syncInputsWithProfile();
      renderProfilePills(autoUpdatedFields);
    }

    saveConversation(requestChatId, requestHistory, getProfile());
  } catch (err) {
    if (currentChatId === requestChatId) {
      removeThinkingIndicator();
      setStatus(err.message || "Could not send the message. Please try again.", true);
    }
  } finally {
    pendingChatId = null;
    sendBtn.disabled = false;
    if (currentChatId === requestChatId && document.activeElement === document.body) {
      chatInput.focus();
    }
  }
}

if (chatForm) chatForm.addEventListener("submit", sendMessage);

if (chatInput) {
  chatInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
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

// Global helper to verify geometry in browser according to Section 6
window.checkLayoutGeometry = function() {
  const main = document.querySelector(".main-wrapper") || document.querySelector(".main") || document.body;
  const scroller = document.getElementById("chat-messages");
  const card = document.querySelector(".bot-message .msg-bubble");
  const rail = document.querySelector(".sources-container");
  const input = document.querySelector(".input-box");
  const profilePanel = document.getElementById("profile-panel");
  const inputs = Array.from(document.querySelectorAll("#profile-panel input"));

  const mRect = main ? main.getBoundingClientRect() : null;
  const sRect = scroller ? scroller.getBoundingClientRect() : null;
  const cRect = card ? card.getBoundingClientRect() : null;
  const rRect = rail ? rail.getBoundingClientRect() : null;
  const iRect = input ? input.getBoundingClientRect() : null;
  const pRect = profilePanel ? profilePanel.getBoundingClientRect() : null;

  const isHome = !document.body.classList.contains("chat-active");
  const isProfileOpen = profilePanel && profilePanel.classList.contains("panel-open");

  // Gap centering: gapLeft = card.left - main.left, gapRight = main.right - (rail ? rail.right : card.right)
  let gapLeft = null;
  let gapRight = null;
  let gapDiff = null;
  if (cRect && mRect) {
    gapLeft = cRect.left - mRect.left;
    const rightRef = (rRect && window.innerWidth >= 1480) ? rRect.right : cRect.right;
    gapRight = mRect.right - rightRef;
    gapDiff = Math.abs(gapLeft - gapRight);
  }

  // Composer input vs card:
  let inputCardDiffLeft = null;
  let inputCardDiffRight = null;
  if (cRect && iRect) {
    inputCardDiffLeft = Math.abs(cRect.left - iRect.left);
    inputCardDiffRight = Math.abs(cRect.right - iRect.right);
  }

  // Scroller right vs window:
  const scrollerRightDiff = sRect ? Math.abs(sRect.right - window.innerWidth) : null;
  const scrollWidthDiff = Math.abs(document.documentElement.scrollWidth - window.innerWidth);

  // Home scroller:
  const homeScrollOk = isHome && sRect ? (scroller.scrollHeight <= scroller.clientHeight) : null;

  // Profile checks:
  let profileRightDiff = null;
  let profileHeightDiff = null;
  let profileInputsOverflow = false;
  let minInputInset = 999;
  if (isProfileOpen && pRect) {
    profileRightDiff = Math.abs(pRect.right - window.innerWidth);
    profileHeightDiff = Math.abs(pRect.height - window.innerHeight);
    inputs.forEach(inp => {
      const inRect = inp.getBoundingClientRect();
      const inset = pRect.right - inRect.right;
      if (inset < minInputInset) minInputInset = inset;
      if (inRect.right > pRect.right) {
        profileInputsOverflow = true;
      }
    });
  }

  const result = {
    viewport: `${window.innerWidth}x${window.innerHeight}`,
    isHome,
    isProfileOpen,
    gapLeft: gapLeft !== null ? Math.round(gapLeft) : null,
    gapRight: gapRight !== null ? Math.round(gapRight) : null,
    gapDiff: gapDiff !== null ? Math.round(gapDiff * 100) / 100 : null,
    cardLeft: cRect ? Math.round(cRect.left) : null,
    cardRight: cRect ? Math.round(cRect.right) : null,
    inputLeft: iRect ? Math.round(iRect.left) : null,
    inputRight: iRect ? Math.round(iRect.right) : null,
    inputCardDiffLeft: inputCardDiffLeft !== null ? Math.round(inputCardDiffLeft * 100) / 100 : null,
    inputCardDiffRight: inputCardDiffRight !== null ? Math.round(inputCardDiffRight * 100) / 100 : null,
    scrollerRightDiff,
    scrollWidthDiff,
    homeScrollOk,
    scrollerScrollHeight: scroller ? scroller.scrollHeight : null,
    scrollerClientHeight: scroller ? scroller.clientHeight : null,
    profileRightDiff,
    profileHeightDiff,
    profileInputsOverflow,
    minInputInset: minInputInset !== 999 ? Math.round(minInputInset) : null
  };

  console.log("LAYOUT_VERIFY:", JSON.stringify(result));
  return result;
};

// Initialize on load
document.addEventListener("DOMContentLoaded", () => {
  currentChatId = "chat_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6);
  currentProfile = loadStoredProfile();
  syncInputsWithProfile();
  renderProfilePills();
  renderHistory();

  // Test / screenshot view modes via URL parameter (?view=...)
  const params = new URLSearchParams(window.location.search);
  const view = params.get("view");
  const scrollPos = params.get("scroll"); // "top", "middle", "bottom"

  if (view === "sidebar" || view === "chat" || view === "four_turn_chat" || view === "two_turn_chat" || view === "profile" || view === "mid_reveal" || view === "thinking") {
    const sampleChats = [
      {
        id: "chat_demo_1",
        title: "Undergraduate CS in Germany",
        updatedAt: Date.now() - 3600000 * 2, // 2 hours ago -> Today
        profile: { country: "Germany", level: "UG", field: "Computer Science" },
        messages: [
          { role: "user", text: "What are public universities in Germany for CS?" },
          { role: "bot", text: "TU Munich and RWTH Aachen offer excellent zero-tuition CS programs [1]." }
        ]
      },
      {
        id: "chat_demo_2",
        title: "Nursing scholarships Canada",
        updatedAt: Date.now() - 86400000, // Yesterday
        profile: { country: "Canada", level: "Diploma", field: "Nursing" },
        messages: [
          { role: "user", text: "Scholarships for nursing diplomas in Ontario?" },
          { role: "bot", text: "Ontario Learn and Stay grant covers full tuition [1]." }
        ]
      },
      {
        id: "chat_demo_3",
        title: "Data Science job outlook 2026",
        updatedAt: Date.now() - 86400000 * 3, // 3 days ago -> Nov 1
        profile: { country: "India", level: "PG", field: "Data Science" },
        messages: [
          { role: "user", text: "Will data science remain in high demand?" },
          { role: "bot", text: "Yes, BLS projects 15%+ growth across AI and analytics [1]." }
        ]
      }
    ];
    localStorage.setItem(STORAGE_KEY, JSON.stringify(sampleChats));
    renderHistory();
  }

  if (view === "sidebar") {
    if (window.innerWidth <= 768) {
      openSidebar();
    }
  } else if (view === "profile") {
    if (profilePanel) profilePanel.style.transition = "none";
    if (profileBackdrop) profileBackdrop.style.transition = "none";
    updateProfileUI({
      country: "India",
      level: "12th",
      field: "CSE",
      marks: "88%",
      budget: "Under ₹2L/yr",
      goal: "Software career",
      language: "English"
    }, false);
    openProfile();
  } else if (view === "thinking") {
    activateChat();
    appendMessage("user", "Compare college diplomas vs university bachelor degrees.");
    showThinkingIndicator();
  } else if (view === "chat" || view === "four_turn_chat" || view === "two_turn_chat" || view === "mid_reveal") {
    activateChat();
    updateProfileUI({
      level: "12th",
      field: "Science",
      country: "India",
      marks: "85%"
    }, false);

    // Turn 1: Career overview (No sources -> Rail stays empty to test consistent 2-col width)
    const q1 = "What are the key career differences between Computer Science, Information Technology, and Software Engineering?";
    const a1 = `Here is a high-level summary of these core disciplines:

### Core Disciplines
* **Computer Science**: Emphasizes computational theory, algorithmic complexity, artificial intelligence, and operating systems fundamentals.
* **Software Engineering**: Focuses on professional lifecycle development, large-scale architectures, automated testing pipelines, and agile methodologies.
* **Information Technology**: Centers on network infrastructure, cybersecurity policy, systems administration, and enterprise database reliability.

All three offer strong career prospects depending on whether you enjoy theoretical programming, production systems, or infrastructure management.`;

    // Turn 2: Computing undergraduate pathways with 4-column comparison table + 3 sources
    const q2 = "What are the best undergraduate pathways in computing, entry requirements, and job outlook?";
    const a2 = `Here is a comprehensive comparison of undergraduate degree pathways in computing [1]:

### Core Computing Disciplines

| Pathway | Duration | Core Focus Areas | Entry Req |
| --- | --- | --- | --- |
| **B.S. Computer Engineering** | 4 Years | Architecture, Hardware-Software Integration, Embedded VLSI | Math, Physics |
| **B.S. Software Engineering** | 4 Years | System Design, Testing, DevOps, Enterprise Scale | Math, CS |
| **B.S. Data Science** | 3-4 Years | Applied Statistics, Machine Learning, Analytics Pipeline | Math, Stats |
| **B.S. Cybersecurity** | 4 Years | Cryptography, Network Defense, Threat Modeling | Math, Networks |

### How to decide
* Assess your aptitude for physical hardware integration versus pure application software architecture before choosing [1].
* Check whether target universities require general engineering first-year admission or direct department placement [2].

### Next step
Review prerequisite coursework in advanced calculus and introductory object-oriented programming [3].`;

    const sources2 = [
      { label: "OFFICIAL", url: "https://www.bls.gov/ooh/computer-and-information-technology/", title: "US Bureau of Labor Statistics - Occupational Outlook", date: "2026-01-20" },
      { label: "API", url: "https://api.open-education.gov/v1/degrees", title: "National Education Degree API", date: "2026-02-14" },
      { label: "VERIFIED", url: "https://education.gov.uk/accreditation", title: "UK Department for Education Directory", date: "2026-03-05" }
    ];

    // Turn 3: Ontario Diploma vs Degree with table + 6 sources
    const q3 = "Can you break down diploma vs degree costs and eligibility in Ontario?";
    const a3 = `Here is a detailed breakdown of college diploma versus university degree pathways in Ontario [1, 2]:

### Ontario Credential Comparison

| Pathway | Eligibility & Marks | Tuition / Year | Key Notes |
| --- | --- | --- | --- |
| **Ontario College Diploma** | 12th Science or equivalent, 45% minimum | ₹30-50k/yr equivalent ($16k CAD) | 2-year practical training, co-op available for working-professionals |
| **Advanced Diploma** | 12th Science, merit-based selection | ₹35-55k/yr equivalent ($18k CAD) | 3-year applied degree pathway with university transfer options |
| **University Bachelor (Honours)** | 12th Science, 70%+ cutoff | ₹80-120k/yr equivalent ($32k CAD) | 4-year research-focused, mandatory 3-hour lab components |
| **Post-Graduate Certificate (International)** | UG degree completion | ₹40-60k/yr equivalent ($19k CAD) | 1-year fast-track, permits ≤20 hrs per week off-campus work |

### How to decide
Consider both your immediate budget and long-term residency plans in Ontario categories [6]. Also check co-op availability across colleges [1][3]; verify employer partnerships directly.

### What to check before choosing
* Confirm Post-Graduation Work Permit (PGWP) eligibility for each designated learning institution [1].
* Review provincial credit transfer agreements if you intend to transition from a 2-year diploma to a 4-year university degree later [4].

### Next step
Schedule an appointment with an academic advisor and prepare your official transcripts [5, 6].`;

    const sources3 = [
      { label: "OFFICIAL", url: "https://www.ontario.ca/page/ministry-colleges-universities", title: "Ontario Ministry of Colleges and Universities", date: "2026-01-15" },
      { label: "API", url: "https://ocas.ca/data/colleges", title: "Ontario Colleges Application Services (OCAS)", date: "2026-02-01" },
      { label: "VERIFIED", url: "https://www.univcan.ca/universities/facts-and-stats/", title: "Universities Canada Institutional Directory", date: "2026-02-28" },
      { label: "COMMUNITY", url: "https://www.collegesontario.org/student-guide", title: "Colleges Ontario Student Experience Guide", date: "2026-03-01" },
      { label: "OFFICIAL", url: "https://www.statcan.gc.ca/ooh/graduates", title: "Statistics Canada Graduate Outcomes", date: "2026-03-10" },
      { label: "OTHER", url: "https://cicic.ca/directory", title: "Canadian Information Centre for International Credentials", date: null }
    ];

    // Turn 4: International scholarships & PGWP co-op + 4 sources
    const q4 = "What scholarships and co-op opportunities are available for international students in Canada?";
    const a4 = `International students have several competitive scholarship programs and co-op employment avenues [1]:

### Key Funding Sources
* **Provincial Tuition Grants**: Certain in-demand STEM and healthcare diplomas offer targeted bursaries [1].
* **Entrance Scholarships**: Tier-1 universities award merit-based entrance grants ranging from $2,000 to $10,000 CAD upon admission [2].
* **Paid Co-Op Work Terms**: 4-month alternating work terms allow students to offset living costs while gaining accredited Canadian industry experience [3].

### Regulatory Reminders
* Ensure your study permit specifically authorizes co-op work before accepting an offer [3].
* Verify that your program maintains Post-Graduation Work Permit (PGWP) eligibility following recent regulatory adjustments [4].`;

    const sources4 = [
      { label: "OFFICIAL", url: "https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada.html", title: "Immigration, Refugees and Citizenship Canada (IRCC)", date: "2026-02-10" },
      { label: "API", url: "https://api.edustudy.ca/scholarships", title: "Canada International Education Exchange API", date: "2026-02-18" },
      { label: "VERIFIED", url: "https://www.co-op.ac.ca/employers", title: "Co-operative Education and Work-Integrated Learning (CEWIL)", date: "2026-02-25" },
      { label: "COMMUNITY", url: "https://reddit.com/r/ImmigrationCanada", title: "r/ImmigrationCanada Student Visa Experiences", date: "1 week ago" }
    ];

    if (view === "mid_reveal") {
      appendMessage("user", q1);
      appendMessage("bot", a1, null, false);
      appendMessage("user", q2);
      appendMessage("bot", a2, sources2, true);
    } else {
      appendMessage("user", q1);
      appendMessage("bot", a1, null, false);
      appendMessage("user", q2);
      appendMessage("bot", a2, sources2, false);
      appendMessage("user", q3);
      appendMessage("bot", a3, sources3, false);
      appendMessage("user", q4);
      appendMessage("bot", a4, sources4, false);
    }

    // Handle scroll position if specified
    if (scrollPos === "middle") {
      setTimeout(() => {
        if (messagesEl) messagesEl.scrollTop = messagesEl.scrollHeight / 2;
      }, 50);
    } else if (scrollPos === "bottom") {
      setTimeout(() => {
        if (messagesEl) messagesEl.scrollTop = messagesEl.scrollHeight;
      }, 50);
    } else if (scrollPos === "top") {
      setTimeout(() => {
        if (messagesEl) messagesEl.scrollTop = 0;
      }, 50);
    }
  }

  // Trigger geometry log for headless testing across all views (wait for slide transitions)
  setTimeout(() => {
    window.checkLayoutGeometry();
  }, 350);
});


const themeToggle = document.getElementById("theme-toggle");
themeToggle.setAttribute("aria-pressed", String(document.documentElement.dataset.theme === "dark"));
themeToggle.addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  themeToggle.setAttribute("aria-pressed", String(theme === "dark"));
  try { localStorage.setItem("portal-theme", theme); } catch {}
});
