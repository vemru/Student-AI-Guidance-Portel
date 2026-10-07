# Wayfinder: Student AI Guidance Portal - Terminal-Native Redesign

> **Design Read (TasteSkill):** Reading this as: terminal-native AI assistant for Indian students, with a restrained/warm/earth-toned conversational language, leaning toward Textual TUI framework + custom TCSS design tokens + zero web dependencies.

---

## Current State Assessment

### What Exists

The project has a **working backend** (FastAPI + PostgreSQL + Alembic) and an **existing TUI** (Textual + httpx) already following a single-chat-pane model.

**Backend capabilities (fully functional):**
- Auth: register, login, JWT session (`/api/v1/auth/*`)
- Scholarships: CRUD, search, filtering by state/category/education/income/marks/pwd (`/api/v1/scholarships`)
- Colleges: CRUD, filtering by state/city/recognition (`/api/v1/colleges`)
- Recommendations: Algorithmic scoring against student profile (`POST /api/v1/recommendations`)
- AI Guidance: Tiered LLM (OpenRouter -> Ollama -> Gemini -> template) with web grounding (`POST /api/v1/recommendations/guidance`)
- Bookmarks: Save/list/remove scholarships (`/api/v1/users/me/bookmarks/*`)
- External sync: Bulk data ingestion (`/api/v1/external/sync`)

**Existing TUI (Textual v1.x):**
- Single chat pane with conversational profile setup
- Login modal
- Natural language + slash-command dual input
- Intent routing in frontend (keyword matching for recommend/save/colleges/bookmarks/profile/help)
- API client covering all endpoints
- Session + profile persistence in `~/.sagp/`

### Critical Backend Gap

The `/recommendations/guidance` endpoint is a **single-shot prompt generator**, not an agent:

1. It pre-computes top 5 scholarship matches and embeds them in the prompt
2. College DB is **never queried** by guidance - only DuckDuckGo scraping
3. No tool-use / function-calling capability
4. No conversation history / multi-turn state
5. No dynamic query formulation based on user intent

This means the current TUI **already compensates** by doing intent routing in the frontend:
- "recommend scholarships" -> calls `/recommendations` directly
- "colleges in Gujarat" -> calls `/colleges?state=Gujarat` directly
- "save the first one" -> calls bookmark API directly
- "general questions" -> calls `/recommendations/guidance`

**This frontend routing is the correct architecture for now.** The backend's guidance endpoint was never designed as an agent orchestrator. Building a backend agent layer would be a large, unnecessary rewrite.

---

## Decision 1: TUI Framework

**Decision: Keep Textual v1.x**

Rationale:
- Already in use, working
- Async-native (critical for non-blocking API calls)
- Rich widget system: `ScrollableContainer`, `Input`, `Markdown`, `Static`, `LoadingIndicator`
- TCSS styling system for design tokens
- Keyboard binding system
- Screen/overlay system for settings and help
- Terminal resize handling built-in
- Active maintenance, good docs

Alternatives considered and rejected:
- `blessed`/`curses`: Too low-level, would require reimplementing everything Textual gives
- `rich` (library only): No interactive widget system, no event loop
- `prompt_toolkit`: Better for readline-style CLIs, not full-screen TUI
- `urwid`: Older, less ergonomic async story
- Custom: No justification for reinventing

---

## Decision 2: Terminal Rendering Architecture

**Decision: Single-app, single-screen with overlay system**

```
┌─────────────────────────────────────────────┐
│  SAGP                     user@email  [?][⚙]│  <- Status bar (8 chars tall conceptually)
├─────────────────────────────────────────────┤
│                                             │
│  Assistant: How can I help you today?       │  <- Scrollable conversation area
│                                             │
│  You can ask about scholarships, colleges,  │
│  eligibility, or anything related to your   │
│  education journey.                         │
│                                             │
│                                             │
│                                             │
│                                             │
├─────────────────────────────────────────────┤
│  > ________________________________________│  <- Input area (docked bottom)
└─────────────────────────────────────────────┘
```

Overlays (pushed as Textual `Screen`s):
- **Login** - modal, blocks interaction until auth complete
- **Settings** - full overlay with sections, dismissible with Esc
- **Help** - quick reference overlay, dismissible with Esc/`?`

No tabs. No sidebar. No multi-pane layout.

---

## Decision 3: Conversation State Architecture

**Decision: Keep frontend intent routing, enhance it**

The current `ChatPane` already routes user input to appropriate API endpoints. This is correct given the backend architecture. Enhance rather than replace:

### Current intent detection (keyword-based):
```python
# Existing pattern in chat.py
if "recommend" in text_lower or "/recommend" in text:
    -> POST /recommendations
elif "save" in text_lower or "/save" in text:
    -> POST /users/me/bookmarks/{id}
elif "colleges" in text_lower or "/colleges" in text:
    -> GET /colleges
# etc.
```

### Enhanced intent detection (same approach, cleaner):
```python
INTENTS = {
    "recommend": ["recommend", "scholarships for me", "eligible", "find scholarships", "matching scholarships"],
    "colleges": ["college", "colleges", "clg", "btech", "university", "institute", "polytechnic"],
    "bookmarks_list": ["bookmarks", "saved", "my saved", "show saved"],
    "bookmark_add": ["save", "bookmark"],
    "bookmark_remove": ["remove", "unsave", "delete bookmark"],
    "profile_update": ["update profile", "change profile", "edit profile", "set my profile"],
    "profile_set": ["set my profile to"],  # One-shot profile set from natural language
    "guidance": None,  # Fallback - everything else goes to AI guidance
}
```

### New: One-shot profile parsing
Support: "Set my profile to Gujarat, General category, diploma student, 78%, family income 4 lakh"
Parse inline, confirm, save - no multi-step interview needed (keep interview as fallback).

### Conversation history
- Maintained in-memory as list of `(role, content, metadata)` tuples
- Displayed in the scrollable area
- Not sent to backend (backend is stateless per call)
- Cleared on `/clear` or session change

---

## Decision 4: API/Data Orchestration

**Decision: Frontend orchestrates, backend serves data**

```
User Input
    │
    ▼
Frontend Intent Router
    │
    ├── "find scholarships in Gujarat" ──► GET /scholarships?state=Gujarat
    │                                      + format results conversationally
    │
    ├── "recommend for me" ──────────────► POST /recommendations (with profile)
    │                                      + format ranked results
    │
    ├── "colleges in Surat" ─────────────► GET /colleges?city=Surat
    │                                      + format college list
    │
    ├── "save the first one" ────────────► POST /users/me/bookmarks/{id}
    │                                      (uses last recommendation context)
    │
    ├── "which is best for me?" ─────────► POST /recommendations/guidance
    │                                      (sends question + profile to LLM)
    │
    └── "general question" ──────────────► POST /recommendations/guidance
                                           (AI guidance with web grounding)
```

**Key principle:** The frontend DOES NOT contain business logic. It:
1. Determines which API to call (routing)
2. Formats API parameters from user input (parsing)
3. Renders API responses conversationally (presentation)

The scoring, eligibility, filtering, and AI generation all remain in the backend.

---

## Decision 5: Backend Changes Required

**Decision: Minimal - one small enhancement**

### No changes needed:
- Auth endpoints - complete
- Scholarships filtering - complete and powerful
- Colleges filtering - complete
- Recommendations scoring - complete
- Bookmarks - complete
- AI guidance - functional as-is

### One enhancement (optional, deferred):
The `/recommendations/guidance` endpoint does not query the college DB. When users ask college questions, the TUI currently handles this by calling `/colleges` directly AND calling guidance for LLM advice. This hybrid approach already works (per STATUS.md).

**No backend changes for v1.** The frontend orchestration handles all conversational use cases adequately.

### Streaming (deferred):
The guidance endpoint returns a complete response. True streaming would require:
- SSE or WebSocket endpoint variant
- LLM provider streaming support (Ollama supports it, Gemini supports it)
- ~50 lines of backend code

**Deferred to v2.** A clean loading/thinking indicator is acceptable initially.

---

## Decision 6: Authentication/Session Management

**Decision: Keep current approach, polish UX**

Current:
- JWT stored in `~/.sagp/session.json`
- Session validated on startup via `GET /auth/me`
- Login modal pushed when invalid/absent
- `Ctrl+L` to logout

Enhancements:
- Login modal redesigned with earth-tone styling
- Registration integrated (toggle login/register, already exists)
- Expired token: catch 401 during any API call, auto-push login modal with friendly message
- Never display JWT tokens
- Status bar shows authenticated email quietly

---

## Decision 7: Profile Persistence Strategy

**Decision: Keep `~/.sagp/profile.json`, add one-shot natural language parsing**

Current:
- `StudentProfile` dataclass with 6 fields
- Stored as JSON in `~/.sagp/profile.json`
- Conversational interview for initial setup
- Profile sent with recommendation/guidance API calls

Enhancements:
- **One-shot parsing:** "Set my profile to Gujarat, General, diploma, 78%, 4 lakh income"
  - Regex + keyword extraction (same aliases system already exists)
  - Confirm and save
- **Profile summary in settings overlay** (not a dashboard)
- Keep conversational interview as fallback when one-shot parse fails
- No backend profile storage needed (profile is a frontend concern for API parameters)

---

## Decision 8: Structured Result Rendering

**Decision: Compact conversational formatting using Markdown**

Textual's `Markdown` widget already renders rich text. Use it for structured data within the conversation flow.

### Scholarships (recommendation results):
```markdown
**1. Merit-cum-Means Scholarship** - 60% match
   Provider: UGC  |  Amount: ₹12,000/yr  |  Deadline: Dec 31
   ✓ State  ✓ Category  ✗ Marks (need 70%, you have 65%)
   → [Apply](https://example.com/apply)

**2. Post-Matric Scholarship for OBC** - 85% match  ✓ Eligible
   Provider: Ministry of Social Justice  |  Amount: ₹25,000/yr
   ✓ All criteria met
   Tips: Apply before Oct deadline, keep income certificate ready
   → [Apply](https://example.com/apply)
```

### Colleges:
```markdown
**L.D. College of Engineering** - Ahmedabad, Gujarat
   Courses: B.Tech, M.Tech  |  Recognized: Yes
   🌐 ldce.ac.in

**SVNIT Surat** - Surat, Gujarat
   Courses: B.Tech, M.Tech, PhD  |  Recognized: Yes
   🌐 svnit.ac.in
```

### Design rules (TasteSkill-adapted):
- No boxed cards - use indentation and line spacing
- Bold for primary identifiers (scholarship name, college name)
- Muted secondary info (provider, location) on same or next line with pipe separators
- Checkmarks/crosses for eligibility criteria (semantic color)
- Match score as percentage, inline
- Links rendered as Markdown links (clickable in Textual)
- Max 5-7 results shown, with "N more available" indicator
- No decorative borders, no ASCII art tables

---

## Decision 9: Settings Architecture

**Decision: Single overlay screen with grouped sections**

Triggered by: `Ctrl+S` or `settings` command

```
┌─────────── Settings ──────────────────────┐
│                                           │
│  Connection                               │
│  API URL: http://localhost:8000/api/v1     │
│                                           │
│  Profile                                  │
│  State: Gujarat                           │
│  Category: General                        │
│  Education: Diploma                       │
│  Marks: 78%                               │
│  Family Income: ₹4,00,000                 │
│  PWD: No                                  │
│                                           │
│  AI Provider                              │
│  Current: openrouter (nemotron-120b)      │
│                                           │
│  Session                                  │
│  Logged in as: student@example.com        │
│  [Logout]                                 │
│                                           │
│                          [Esc to close]    │
└───────────────────────────────────────────┘
```

Settings that map to real functionality only:
- **API URL** - currently hardcoded, make configurable
- **Profile fields** - editable from settings (in addition to conversational)
- **AI provider display** - read-only, shows what the backend reports in guidance responses
- **Session** - email display, logout action

Do NOT expose:
- Model selection (backend controls this)
- Temperature/style controls (no backend support)
- Response length controls (no backend support)
- Fake settings for unimplemented features

---

## Decision 10: Keyboard Interaction Model

| Key | Action |
|-----|--------|
| `Enter` | Send message |
| `PageUp` / `PageDown` | Scroll conversation |
| `Ctrl+L` | Logout |
| `Ctrl+S` | Open settings overlay |
| `?` or `F1` | Open help overlay |
| `Escape` | Close overlay / cancel current operation |
| `Ctrl+C` | Interrupt running request (cancel API call) |
| `q` | Quit (with confirmation if mid-conversation) |
| `↑` / `↓` (in input) | Command history navigation |
| `Tab` | Focus cycling (minimal - mostly input focused) |

---

## Decision 11: Visual Design / Token System

### TasteSkill Dials (adapted for terminal):

| Dial | Value | Rationale |
|------|-------|-----------|
| `DESIGN_VARIANCE` | **3** | Highly predictable, conversation-focused layout. No asymmetry needed. |
| `MOTION_INTENSITY` | **2** | Terminal. Loading spinner only. No animation. |
| `VISUAL_DENSITY` | **5** | Balanced - conversation needs breathing room, structured data needs compactness. |

### Color Token System (TCSS):

```css
/* Earth-toned, warm, restrained palette */

/* Backgrounds */
$surface:         #1c1917;     /* warm charcoal - main bg (stone-900 equivalent) */
$surface-alt:     #231f1b;     /* slightly lighter warm charcoal */
$surface-overlay: #292524;     /* overlay/modal bg (stone-800) */

/* Text */
$text-primary:    #e7e0d8;     /* warm off-white / cream */
$text-secondary:  #a8a29e;     /* muted warm gray (stone-400) */
$text-muted:      #78716c;     /* subdued (stone-500) */

/* Semantic */
$accent:          #a3866a;     /* muted sand/warm brown - primary accent */
$accent-subtle:   #8b7355;     /* darker accent for borders */
$success:         #6b8f71;     /* subdued olive green - eligible/success */
$warning:         #c4956a;     /* warm amber - warnings */
$error:           #b5544e;     /* muted brick red - errors */
$info:            #7d8fa3;     /* cool muted blue-gray - info/links */

/* Interactive */
$input-bg:        #292524;     /* input field background */
$input-border:    #44403c;     /* input border (stone-700) */
$input-focus:     #a3866a;     /* focus ring matches accent */

/* User/AI message differentiation */
$user-msg:        #d6cfc7;     /* slightly brighter for user text */
$ai-msg:          #e7e0d8;     /* standard text for AI responses */
```

### Typography hierarchy (terminal):
- **App title:** Bold, accent color
- **AI responses:** Regular weight, primary text color
- **User messages:** Bold or distinct color, clearly differentiated
- **Structured data labels:** Secondary text color, compact
- **Structured data values:** Primary text color
- **Status/meta info:** Muted text color, small
- **Errors:** Error color, clear language
- **Input placeholder:** Muted text color

### Anti-patterns (TasteSkill adapted for terminal):
- ❌ No neon terminal colors (no bright green-on-black)
- ❌ No excessive box-drawing characters
- ❌ No ASCII art decorations
- ❌ No emoji overuse (minimal, semantic only: ✓ ✗ for eligibility)
- ❌ No decorative borders around every element
- ❌ No dashboard-style panels
- ❌ No color for color's sake
- ❌ No gradient text (terminal doesn't support it anyway)
- ❌ No fake glassmorphism
- ❌ No hacker aesthetic
- ❌ No oversized headers eating terminal real estate

### Patterns to use:
- ✓ Indentation for hierarchy
- ✓ Bold for emphasis
- ✓ Pipe separators for inline metadata
- ✓ Whitespace for grouping
- ✓ Consistent left alignment
- ✓ Color only for semantic meaning
- ✓ Compact structured data within conversation flow
- ✓ Clear visual separation between user/AI messages

---

## Decision 12: Loading / Streaming Strategy

**Decision: Thinking indicator, no streaming (v1)**

When an API call is in progress:
```
  You: Find scholarships I'm eligible for in Gujarat

  Thinking...                               <- Animated dots or spinner
```

Implementation:
- Mount Textual `LoadingIndicator` or custom `Static` with "Thinking..." text
- Auto-scroll to keep it visible
- Remove on response arrival
- `Ctrl+C` cancels the in-flight request

Streaming deferred because:
1. Backend guidance endpoint is not a streaming endpoint
2. Recommendation/college/bookmark endpoints return complete responses
3. A clean loading state is acceptable UX
4. Faking streaming (character-by-character reveal of a complete response) would violate the "do not fake" principle

---

## Decision 13: Empty State Design

```
  Student AI Guidance Portal

  How can I help you with your education journey?

  You can ask me things like:
    - "Find scholarships I'm eligible for"
    - "Show me colleges in Surat"
    - "Am I eligible for post-matric scholarships?"
    - "What documents do I need to apply?"

  Type below to get started. Press ? for help.

  > _
```

Rules:
- Application name, clear and simple
- One welcoming question
- 4 example prompts showing capability range
- Hint about help key
- Input cursor ready
- No marketing copy, no illustrations, no decorative elements
- No version numbers, no build info

---

## Decision 14: Error Handling

All errors rendered as conversational AI messages:

| Scenario | User-facing message |
|----------|-------------------|
| Backend unreachable | "I couldn't reach the guidance server. Make sure the backend is running at {url}." |
| Auth expired (401) | "Your session has expired. Please log in again." + auto-push login |
| Auth failed (login) | "Invalid email or password. Please try again." |
| Validation error | "I didn't understand that. Could you rephrase?" |
| Empty results | "I couldn't find any scholarships matching those criteria. Try broadening your search." |
| Timeout | "The request took too long. The AI provider might be busy - try again in a moment." |
| AI provider fallback | Shown subtly: "(via template fallback)" in muted text below response |
| Network error | "Network error. Check your internet connection and try again." |

Technical details (stack traces, HTTP codes) hidden behind debug mode or logged to file, never shown in the conversation.

---

## Architecture Summary

```
┌─────────────────────────────────────────┐
│           Terminal (Textual App)         │
│                                         │
│  ┌───────────────────────────────────┐  │
│  │     Scrollable Conversation       │  │
│  │     (Markdown + Static widgets)   │  │
│  │                                   │  │
│  │  - User messages                  │  │
│  │  - AI responses                   │  │
│  │  - Structured results             │  │
│  │  - Loading indicators             │  │
│  │  - Error messages                 │  │
│  └───────────────────────────────────┘  │
│  ┌───────────────────────────────────┐  │
│  │  > Input ________________________ │  │
│  └───────────────────────────────────┘  │
│                                         │
│  Overlays: Login | Settings | Help      │
│                                         │
│  ┌───────────────────────────────────┐  │
│  │  Intent Router                    │  │
│  │  (keyword + pattern matching)     │  │
│  └──────────┬────────────────────────┘  │
│             │                           │
│  ┌──────────▼────────────────────────┐  │
│  │  API Client (httpx async)         │  │
│  │  - /auth/*                        │  │
│  │  - /scholarships                  │  │
│  │  - /colleges                      │  │
│  │  - /recommendations              │  │
│  │  - /recommendations/guidance      │  │
│  │  - /users/me/bookmarks/*         │  │
│  └──────────┬────────────────────────┘  │
│             │                           │
│  ┌──────────▼────────────────────────┐  │
│  │  Response Formatter               │  │
│  │  (API data → conversational MD)   │  │
│  └───────────────────────────────────┘  │
│                                         │
│  Persistence: ~/.sagp/                  │
│  - session.json (JWT)                   │
│  - profile.json (student profile)       │
│  - config.json (API URL, preferences)   │
└─────────────────────────────────────────┘
         │
         │ HTTPS / HTTP
         ▼
┌─────────────────────────────────────────┐
│  FastAPI Backend (UNCHANGED)            │
│  PostgreSQL + Alembic                   │
│  Recommendation Engine                  │
│  AI Guidance (OpenRouter/Ollama/Gemini) │
└─────────────────────────────────────────┘
```

---

## Implementation Plan

### Phase 1: Core Rewrite (this session)
1. New TCSS with earth-tone design tokens
2. Redesigned `app.py` with clean status bar
3. New `chat.py` with enhanced intent routing and response formatting
4. Redesigned `login.py` with minimal auth modal
5. New `settings.py` overlay screen
6. New `help.py` overlay screen
7. Enhanced `config.py` with settings persistence
8. Enhanced `api_client.py` with better error handling
9. New `formatter.py` for conversational response rendering

### Phase 2: Polish (follow-up)
- Command history in input
- Ctrl+C request cancellation
- Profile one-shot natural language parsing
- Refined structured data rendering
- Edge case error handling

### Phase 3: Future (deferred)
- Streaming responses (requires backend SSE endpoint)
- Conversation export
- Multi-session conversation persistence

---

## Files to Create/Modify

| File | Action | Purpose |
|------|--------|---------|
| `tui/sagp/styles.tcss` | **Rewrite** | Earth-tone design tokens, new layout |
| `tui/sagp/app.py` | **Rewrite** | Clean app shell with status bar |
| `tui/sagp/screens/chat.py` | **Rewrite** | Enhanced conversation engine |
| `tui/sagp/screens/login.py` | **Rewrite** | Minimal auth modal |
| `tui/sagp/screens/settings.py` | **Create** | Settings overlay |
| `tui/sagp/screens/help.py` | **Create** | Help overlay |
| `tui/sagp/config.py` | **Enhance** | Add settings persistence, API URL config |
| `tui/sagp/api_client.py` | **Enhance** | Better error handling, timeout config |
| `tui/sagp/formatter.py` | **Create** | Structured data -> conversational Markdown |
| `tui/pyproject.toml` | **Keep** | No dependency changes needed |

> [!IMPORTANT]
> No backend changes in v1. The frontend orchestration model is sufficient.
> No new dependencies needed. Textual + httpx cover everything.
