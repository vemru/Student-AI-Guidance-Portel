# PRD — Student AI Guidance Portal (Final-Sem Scope)

## 1. One-sentence goal

An **AI counselor for every student, at any level and in any field**: ask
"what should I do next?" and get personalised guidance on courses, colleges,
financial help and career paths — with sources for every fact.

## 2. No restriction on who can use it

No fixed list of stages, degrees, streams or regions. Examples it must handle:

| Student | Example question |
|---|---|
| Class 9–10 | "I'm in 10th. Should I do 12th science, or a diploma?" |
| Class 12 | "I want CSE. Which colleges fit my budget and marks?" |
| Diploma / ITI | "I did a diploma. How do I get into a B.Tech?" |
| Undergrad (any field) | "I'm in CSE 3rd year: MTech, MS abroad, MBA or a job?" |
| Arts / commerce / medical / law | "I'm in BCom. What can I do after, and what exams matter?" |
| Postgrad / working | "I have an MSc. How can I move into data science?" |
| Money | "Any scholarship or education loan for my situation?" |
| Any language | The student writes in Hindi/Gujarati/English/etc.; the bot replies in the same language. |
| Study/work abroad | "I'm from Kenya and want to study nursing in Canada. What are the steps and costs?" |
| **Job outlook** | "If I do this degree, will I get a job?" "Is data science still worth it? What's happening in the market?" |

**No region limit.** There is no default country, state or city anywhere in the
product. The bot asks where the student lives and where they could study or work,
then uses sources from *those* places. Same method for India, Gujarat, Nigeria,
Germany or anywhere else.

## 3. How it stays accurate while covering everything

Two kinds of content, handled differently:

| Kind | Examples | How the bot handles it |
|---|---|---|
| **Guidance** | Pros/cons of diploma vs 12th, how to choose a career, study plans | LLM reasoning for any student. Labelled "general guidance". Asks questions when the profile is thin. |
| **Facts** | Fees, cutoffs, deadlines, eligibility, rankings, scholarship amounts, exam dates | Only from retrieved sources (live search of official pages, or the verified library). Cited with link + date. If none found: "I couldn't verify this — check <official site>". **Never from the model's memory.** |
| **Job outlook** | Will this degree/skill lead to jobs? Hiring trends, layoffs, in-demand skills, salary ranges, industry news | From **recent** sources found by search: news, labour-statistics bodies, industry/job-market reports. Shows what is happening, why, source dates, and what is uncertain. **An outlook, never a promise.** |

Trust labels shown on every fact: **Verified library** (human-checked) ·
**Official source** (gov / university / exam body found by search) ·
**Other source** (news/blogs, clearly flagged) · **Not verified**.

## 4. Student profile

Built conversationally. The bot asks short follow-ups (current level, field,
marks, where they live, where they could study or work, category/eligibility factors if relevant, budget, goal) and keeps a small
profile object in the browser. A side panel shows it and lets the student edit it.
No names, phone, Aadhaar or email. **Chats are not stored on the server.**

## 5. MUST have

1. Chat UI (one page) + editable profile panel, any language
2. `POST /api/chat` → `{answer, sources[], profile_update}`
3. Counselor system prompt: asks clarifying questions, compares options with pros/cons, gives next steps, never decides for the student
4. **RAG over a small index** (embeddings + ChromaDB, built from a human-listed set of official pages and a few APIs) **plus** live web search (≤3 per answer) with source-quality ranking: official first, for **any country** — see `DATA_PLAN.md`
5. Citation rule: every fact has a source label; unverifiable → says so
6. Eligibility answers phrased as "likely / unclear / unlikely" **and showing the criterion from the source** — never "you are eligible"
7. **Job-outlook answers** for "will I get a job if I do X?": uses recent (ideally last 12 months), dated sources; gives demand trend, evidence, in-demand skills, risks, and alternatives; states uncertainty; never guarantees
8. Safety behaviours: supportive response if a student shows distress; warns about fee-for-admission scams; no guarantee of admission or results
9. Evaluation set of 30 questions across levels/fields/countries/languages with a scoring sheet
10. README + report outline

## 6. Nice to have (only after MUST, with human approval)

- Verified library (20–30 human-checked entries for your home region) used before web search — your "gold standard" layer, great for the report
- Compare two colleges/courses side by side
- Voice input
- Downloadable one-page "my plan" summary (generated in the browser)

## 7. Out of scope (goes in the report's Future Scope)

Link-following crawler or scheduled monitoring of sites · Reddit data (its API is closing to new users — see `DATA_PLAN.md`) · document hashing/provenance ·
accounts and saved history · applying on a student's behalf · live seat/cutoff
tracking · admin dashboard · mobile app · Docker/CI/cloud deployment.

## 8. Demo script (~5 minutes)

1. Class 10 student: "diploma or 12th science?" → bot asks 2 questions, then compares with pros/cons.
2. Same student in Hindi/Gujarati → reply in that language.
3. Class 12 student: "CSE colleges under ₹1L/year" → shortlist with cited, labelled sources.
4. "Any scholarship for me?" → candidates with criteria shown and likely/unclear labels.
5. A BCom student asks about careers → works outside engineering.
6. "If I do this degree, will I get a job?" → outlook from recent news/labour data, with dates, trends, in-demand skills and uncertainty. Same question for a student in another country.
7. Ask for a specific cutoff the search can't confirm → bot admits it and points to the official site.
8. A stressed message ("I failed, my parents will be angry") → supportive, practical, no lecture.
9. Show the 30-question eval results.

## 9. Success criteria

- [ ] Runs locally with 3 commands
- [ ] Demo script works end to end
- [ ] 30-question eval: ≥ 90% have no invented facts; ≥ 90% of facts are cited; "unknown" handled honestly
- [ ] Works for at least 5 levels/fields, 5 countries and 2 languages in the eval
- [ ] Job-outlook answers cite recent dated sources and never promise a job
- [ ] You can explain the full flow in a viva without reading code
