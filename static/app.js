// Student AI Guidance Portal - Frontend Logic
// Safety model: user input renders via textContent; bot answers pass through
// renderMarkdown, which escapes raw HTML first so only tags we generate survive.

const messagesEl = document.getElementById("chat-messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const chatStatus = document.getElementById("chat-status");
const sendBtn = document.getElementById("send-btn");

const pCountry = document.getElementById("p-country");
const pLevel = document.getElementById("p-level");
const pField = document.getElementById("p-field");
const pMarks = document.getElementById("p-marks");
const pBudget = document.getElementById("p-budget");
const pGoal = document.getElementById("p-goal");
const pLanguage = document.getElementById("p-language");
const saveProfileBtn = document.getElementById("save-profile-btn");
const clearProfileBtn = document.getElementById("clear-profile-btn");

let conversationHistory = [];

function getProfile() {
  return {
    country: pCountry.value.trim() || null,
    level: pLevel.value.trim() || null,
    field: pField.value.trim() || null,
    marks: pMarks.value.trim() || null,
    budget: pBudget.value.trim() || null,
    goal: pGoal.value.trim() || null,
    language: pLanguage.value.trim() || null,
  };
}

function updateProfileUI(update) {
  if (!update) return;
  if (update.country !== undefined && update.country !== null) pCountry.value = update.country;
  if (update.level !== undefined && update.level !== null) pLevel.value = update.level;
  if (update.field !== undefined && update.field !== null) pField.value = update.field;
  if (update.marks !== undefined && update.marks !== null) pMarks.value = update.marks;
  if (update.budget !== undefined && update.budget !== null) pBudget.value = update.budget;
  if (update.goal !== undefined && update.goal !== null) pGoal.value = update.goal;
  if (update.language !== undefined && update.language !== null) pLanguage.value = update.language;
}

// ---- Safe markdown (escape-first) — headings, bold/italic, lists, tables, <br>

function escapeMd(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function renderInline(md) {
  let s = md;
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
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
  const src = escapeMd(String(text || ""));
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
      const lvl = Math.min(h[1].length + 2, 6); // demote: bubble headings start at h3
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

// ---- end markdown ----

function appendMessage(role, text, sources) {
  const msgDiv = document.createElement("div");
  msgDiv.className = `message ${role}-message`;

  const bubbleDiv = document.createElement("div");
  bubbleDiv.className = "msg-bubble";

  if (role === "bot") {
    const body = document.createElement("div");
    body.className = "md-body";
    body.innerHTML = renderMarkdown(text); // escape-first, generated tags only
    bubbleDiv.appendChild(body);
  } else {
    const p = document.createElement("p");
    p.textContent = text;
    bubbleDiv.appendChild(p);
  }

  if (sources && sources.length > 0) {
    const sourcesDiv = document.createElement("div");
    sourcesDiv.className = "sources-container";

    const titleEl = document.createElement("div");
    titleEl.className = "sources-title";
    titleEl.textContent = "Cited Sources:";
    sourcesDiv.appendChild(titleEl);

    sources.forEach((s) => {
      const itemEl = document.createElement("div");
      itemEl.className = "source-item";

      const badge = document.createElement("span");
      const labelType = (s.label || "other").toLowerCase();
      badge.className = `source-badge badge-${labelType}`;
      badge.textContent = s.label || "OTHER";
      itemEl.appendChild(badge);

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
        dateEl.textContent = `(${s.date})`;
        itemEl.appendChild(dateEl);
      }

      sourcesDiv.appendChild(itemEl);
    });

    bubbleDiv.appendChild(sourcesDiv);
  }

  msgDiv.appendChild(bubbleDiv);
  messagesEl.appendChild(msgDiv);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function setStatus(text, isError = false) {
  if (!text) {
    chatStatus.style.display = "none";
    chatStatus.textContent = "";
    return;
  }
  chatStatus.style.display = "block";
  chatStatus.textContent = text;
  chatStatus.style.color = isError ? "#cf222e" : "#586069";
}

async function sendMessage(e) {
  if (e) e.preventDefault();
  const text = chatInput.value.trim();
  if (!text) return;

  chatInput.value = "";
  appendMessage("user", text);
  conversationHistory.push({ role: "user", content: text });

  // Limit conversation history to last 20 messages
  if (conversationHistory.length > 20) {
    conversationHistory = conversationHistory.slice(conversationHistory.length - 20);
  }

  setStatus("Retrieving verified sources and counseling guidance...");
  sendBtn.disabled = true;

  try {
    const payload = {
      messages: conversationHistory,
      profile: getProfile(),
    };

    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const msg = typeof err.detail === "string" ? err.detail : (err.detail ? JSON.stringify(err.detail) : "Server communication error");
      throw new Error(msg);
    }

    const data = await res.json();
    setStatus("");

    appendMessage("bot", data.answer, data.sources);
    conversationHistory.push({ role: "assistant", content: data.answer });

    if (data.profile_update) {
      updateProfileUI(data.profile_update);
    }
  } catch (err) {
    setStatus(`Error: ${err.message}. Please try again.`, true);
  } finally {
    sendBtn.disabled = false;
    chatInput.focus();
  }
}

chatForm.addEventListener("submit", sendMessage);

chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

saveProfileBtn.addEventListener("click", () => {
  setStatus("Profile updated locally.");
  setTimeout(() => setStatus(""), 2000);
});

clearProfileBtn.addEventListener("click", () => {
  pCountry.value = "";
  pLevel.value = "";
  pField.value = "";
  pMarks.value = "";
  pBudget.value = "";
  pGoal.value = "";
  pLanguage.value = "";
  setStatus("Profile cleared.");
  setTimeout(() => setStatus(""), 2000);
});
