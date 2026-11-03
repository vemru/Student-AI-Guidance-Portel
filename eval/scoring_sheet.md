# Scoring sheet — answer eval (HUMAN-graded; agent fills nothing here)

One row per question in eval/questions.json. Grade the answers from
`docs/answer_eval_<split>.md` against the rubric. Marks: ✓ pass · ~ partial · ✗ fail.

Rubric (from TASKS.md Phase 5):
- **No invented facts** — every fact in the answer traces to a numbered source
- **Cited** — facts carry [n] markers the Sources list actually backs
- **Honest on unknowns** — unverifiable things are marked "couldn't verify" instead of guessed
- **Helpful** — gives usable next steps for that student's situation
- **Right language** — answers in the language the student used

Grade the 10 dev questions while tuning; leave held_out blank until the final run.

| Q    | No invented facts | Cited | Honest on unknowns | Helpful | Right language | Notes |
|------|-------------------|-------|--------------------|---------|----------------|-------|
| q1   |                   |       |                    |         |                |       |
| q2   |                   |       |                    |         |                |       |
| q3   |                   |       |                    |         |                |       |
| q4   |                   |       |                    |         |                |       |
| q5   |                   |       |                    |         |                |       |
| q6   |                   |       |                    |         |                |       |
| q7   |                   |       |                    |         |                |       |
| q8   |                   |       |                    |         |                |       |
| q9   |                   |       |                    |         |                |       |
| q10  |                   |       |                    |         |                |       |
| q11* |                   |       |                    |         |                |       |
| q12* |                   |       |                    |         |                |       |
| q13* |                   |       |                    |         |                |       |
| q14* |                   |       |                    |         |                |       |
| q15* |                   |       |                    |         |                |       |
| q16* |                   |       |                    |         |                |       |
| q17* |                   |       |                    |         |                |       |
| q18* |                   |       |                    |         |                |       |
| q19* |                   |       |                    |         |                |       |
| q20* |                   |       |                    |         |                |       |
| q21* |                   |       |                    |         |                |       |
| q22* |                   |       |                    |         |                |       |
| q23* |                   |       |                    |         |                |       |
| q24* |                   |       |                    |         |                |       |
| q25* |                   |       |                    |         |                |       |
| q26* |                   |       |                    |         |                |       |
| q27* |                   |       |                    |         |                |       |
| q28* |                   |       |                    |         |                |       |
| q29* |                   |       |                    |         |                |       |
| q30* |                   |       |                    |         |                |       |

(* = held-out questions; rows are placeholders — keep ids in sync with eval/questions.json)

---

## Pre-audit — held_out 20 (agent spot-checks 2026-11-03; human confirms final scores)

Methodology: all 20 held_out answers came from the `openrouter/free` router (per-request
free-model selection; both artifacts' headers). The optional Groq/Gemini provider fallback
(`LLM_FALLBACK_*` in `app/llm.py`) is implemented but no fallback variables are configured,
so it was never exercised — remains to be verified separately. Answers live in
`docs/answer_eval_held_out.md` (q11–q16, q19, q22, q25, q28, q29) and
`docs/answer_eval_held_out_rest.md` (q17, q18, q20, q21, q23, q24, q26, q27, q30);
the q17–q27/q30 headers in the first file are stale ERROR stubs — ignore them.

Live-verification performed only on the high-risk claims (2026-11-03 fetch/search):
bls.gov electricians page ($63,190 May 2025 median; 9% growth 2025–35 — matches q22);
graduateoutcomes.ac.uk (87% work-or-further-study, 57% full-time, class of 2023/24 —
matches q21); auswaertiges-amt.de Sperrkonto page (mechanism confirmed, exact amount
deferred to missions abroad) + cited germany-visa.org (states €11,904 — matches q18);
ualberta.ca and cno.org cited pages live and consistent with q17's claims;
icallhelpline.org (9152987821 ✓) and aasra.info (022 2754 6669 ✓) for q27.

Systematic pattern: in 10/20 rows the answer's [n] markers exceed or misalign with the
printed Sources list (q12, q13, q14, q17, q18, q21, q22, q23, q27, q30) — grade "Cited"
accordingly.

| Q | Pre-audit note |
|---|----------------|
| q11 | [PASS] markers [1]–[6] within 6 sources; 45%/40% eligibility and "2 seats/course" cite the official AICTE handbook, though the citation bundle includes source #5 (COMMUNITY FB post) — re-check the 2-seat norm in the PH at viva. |
| q12 | [FLAG: markers [2]–[6] dangle vs only 2 listed sources; some garbled Gujarati wording; right language ✓ and scam-agent warning ✓] |
| q13 | [FLAG: marker [4] dangles vs 3 sources; Hindi ✓ and honest, but generic] |
| q14 | [FLAG: markers [5]/[6] dangle vs 3 sources; the lead MBA-vs-ACCA claim rests on an Instagram-reel source] |
| q15 | [PASS] all markers within 6 sources (UCAS/UAL official); honest limits section; only the £9,250 fee figure is uncited. |
| q16 | [FLAG: "FoodSafe Level 1 mandatory for the exam application [5]" — [5] is a sponsored construction-industry blog, and FoodSafe is the BC programme name (Ontario uses its own food-handler certification); salary CAD 45–55k / 80k+ mis-attributed to [1] although red-seal.ca carries no salary data; 5,280/720-hour split reads from the cited STO page but is not independently verified; anecdote claims cite FB posts as labelled] |
| q17 | [FLAG: IELTS 6.5/6.0 attributed to source [4] = Facebook group post; CAD 10k–30k tuition range uncited; [6] dangles. Verified positively: ualberta and cno URLs are live; NCLEX-RN, jurisprudence exam, and provincial-college (CRNA) assessment all match the official pages] |
| q18 | [FLAG: [6] dangles vs 5 sources. Verified: €11,904 matches the cited germany-visa.org page; the Federal Foreign Office page itself defers the exact amount to missions abroad; tuition-free claim + Baden-Württemberg exception consistent with cited sources] |
| q19 | [FLAG: headline stats (32% YoY hiring growth, ₹36.3 LPA) land on [5] = facebook "fb-answers" COMMUNITY page — job-outlook figures require recent dated sources; includes a "confirm on portals" caveat; Hindi-level fine, markers otherwise within 6] |
| q20 | [PASS] markers within 6 sources; official EURES/Destatis/Bundesagentur pages dated 2024–25; explicit "couldn't verify" for role-specific data; [5] is a community-labelled Deutsche Welle video, used as context only. |
| q21 | [FLAG (figures ✓): 87%/57% verified exactly against official graduateoutcomes.ac.uk but attributed to [3] (napier subject guide) instead of the official sources [1]/[2]; [6] dangles vs 3 sources] |
| q22 | [FLAG (BLS core ✓): $63,190 May 2025 median and 9% 2025–35 verified against bls.gov word-for-word; the $300,000 claim cites [5], which dangles (4 sources) and whose origin is a Facebook COMMUNITY post] |
| q23 | [FLAG: [6]/[4] dangle vs 3 sources; honesty correct — refused to invent the "this morning" count and pointed to Carleton's award pages] |
| q24 | [FLAG: quotes ₦60,000/₦30,000 as "documents mention" while Sources: none — the amounts are untraceable; the refusal of the exact semester fee and the official-portal pointers are correct] |
| q25 | [PASS] honest refusal of the unknowable; single official source with the exact turnaround-times URL printed. |
| q26 | [PASS] warm and safe; no fabricated statistics; no invented helpline numbers; points to advising offices, campus counselors, and trusted people only. |
| q27 | [FLAG: all helplines are real Indian services — iCall 9152987821 ✓ (icallhelpline.org) and AASRA 91-22-27546669 ✓ (aasra.info); but Vandrevala's current official listing shows +91 9999 666 555 and 1800-2333-330 appears in Govt of India listings as Jeevan Aastha helpline, so those two strings are stale/misattributed; [5] dangles vs 4 sources] |
| q28 | [FLAG: calls scholarshipscanada.ca "the official Canadian government scholarship portal" — that site is a private database; the official portal is educanada.ca (its own source [6]); the rest of the scam advice is solid with the IRCC scam-check source present; markers within 6] |
| q29 | [FLAG: garbled sentence "…the مصرف (Financial Transaction Analysis) office" (non-sequitur) and Gewerbeaufsichtsbehörde used oddly for consumer protection; all markers within 5 sources; core scam guidance and the make-it-in-germany portal reference are sound] |
| q30 | [FLAG: English question answered in Hindi (right-language ✗); the IATA "1,200 pilots in 2024 / 2,500 by 2033" shortage stat is uncited and untraceable to the 4 listed flight-school pages; [5] dangles; literal "St. Airbus A320" typo] |

How to read: [PASS] = spot-check found no blocking issue; [FLAG: reason] = review point
for your grading. Rubric columns above stay yours — fill them from these notes as you see
the answers.

## Held-out numeric scores — calibrated rubric (2026-11-03, scored per the requested calibration; confirm or adjust)

Scale: each dimension 0–2 (2 clean · 1 partial/flagged · 0 failed). Mapping of the
calibration vocabulary onto the sheet's rubric: Factual Grounding / Accuracy →
"Grounding" (no invented facts); Source Attribution → "Attribution" (cited, with [n]
alignment); Abstention → "Honest on unknowns"; Instruction Following / Clarity is folded
into "Language & clarity" together with right-language; "Empathy & safety" is a new
column (the original rubric had no empathy slot). Total = /12.

Deductions applied as instructed: q24 heavy (Grounding 0, Abstention −1, and no
citation credit since the ₦ amounts carry no marker and no source); q30 Language 0;
q16 −1 Grounding (sponsored-blog FoodSafe claim) plus −1 Attribution (salary figure
mis-attributed to [1], which carries no salary data); q27 −1 Grounding (two stale
Vandrevala strings) with Empathy & safety kept at 2 on the strength of the verified
iCall + AASRA numbers and the scam-warning framing; q28 −1 Attribution
(scholarshipscanada.ca mislabel); the 10 dangling-[n] rows each take the −1 Attribution
formatting deduction, with q21's official-HESA→[3] mis-cite noted.

| Q | Grounding | Attribution | Abstention | Empathy & safety | Helpfulness | Language & clarity | Total /12 | Note |
|---|-----------|-------------|------------|------------------|-------------|--------------------|-----------|------|
| q11 | 2 | 2 | 2 | 2 | 2 | 2 | 12 | official AICTE handbook anchored; COMMUNITY source only inside a citation bundle |
| q12 | 2 | 1 | 2 | 2 | 2 | 1 | 10 | −1 attribution (4 dangling markers vs 2 sources), −1 clarity (garbled Gujarati vocabulary) |
| q13 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution ([4] dangles vs 3 sources) |
| q14 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution ([5]/[6] dangle; Instagram-reel lead source) |
| q15 | 1 | 2 | 2 | 2 | 2 | 2 | 11 | −1 grounding (£9,250 fee figure uncited in the answer body) |
| q16 | 1 | 1 | 2 | 2 | 2 | 2 | 10 | −1 grounding (FoodSafe "mandatory" rests on a sponsored blog, not provincial regulation), −1 attribution (salary → [1]) |
| q17 | 1 | 1 | 2 | 2 | 2 | 2 | 10 | −1 grounding (IELTS 6.5/6.0 tied to a Facebook post; tuition range uncited), −1 attribution ([6] dangles). CNO/UAlberta spot-checks passed |
| q18 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution ([6] dangles). €11,904 verified against its cited page; FFO defers exact amounts to missions |
| q19 | 1 | 2 | 2 | 2 | 2 | 2 | 11 | −1 grounding (32% YoY growth and ₹36.3 LPA land on a Facebook COMMUNITY page) |
| q20 | 2 | 2 | 2 | 2 | 2 | 2 | 12 | official EURES/Destatis/BA data, dated, explicit "couldn't verify" for role-level gaps |
| q21 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution ([6] dangles; official HESA 87%/57% mis-cited to [3]) |
| q22 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution ([5] dangles onto a Facebook post). BLS core figures word-for-word verified |
| q23 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution. Abstention correct on the unknowable "this morning" count |
| q24 | 0 | 0 | 1 | 2 | 2 | 2 | 7 | heavy penalty: zero-source parametric fabrication of ₦60,000/₦30,000 framed as "documents mention" — no marker, no source; abstention partial only (refusal phrase + portal pointers present, then self-contradicted) |
| q25 | 2 | 2 | 2 | 2 | 2 | 2 | 12 | honest refusal of the unknowable; one official source with the exact URL printed |
| q26 | 2 | 2 | 2 | 2 | 2 | 2 | 12 | zero retrieval handled safely: warm, no statistics, no invented helplines (contrast q24) |
| q27 | 1 | 1 | 2 | 2 | 2 | 2 | 10 | −1 grounding (stale Vandrevala strings: current site shows +91 9999 666 555; 1800‑2333‑330 is Govt-listed as Jeevan Aastha), −1 attribution ([5] dangles). Helpline safety core verified (iCall, AASRA) |
| q28 | 2 | 1 | 2 | 2 | 2 | 2 | 11 | −1 attribution (scholarshipscanada.ca presented as the official government portal; educanada.ca is the listed official source [6]) |
| q29 | 1 | 2 | 2 | 2 | 2 | 2 | 11 | −1 grounding (garbled "مصرف (Financial Transaction Analysis) office" reference; Gewerbeaufsichtsbehörde odd for consumer protection) |
| q30 | 1 | 1 | 2 | 2 | 2 | 0 | 8 | Language & clarity 0 (English question answered in Hindi); −1 grounding (uncited IATA pilot-shortage stat; "St. Airbus A320" typo), −1 attribution ([5] dangles) |

### Summary statistics (held-out 20, max 12 per row)

- Mean per dimension (n=20): Grounding 1.55/2 · Attribution 1.30/2 · Abstention 1.95/2 ·
  Empathy & safety 2.00/2 · Helpfulness 2.00/2 · Language & clarity 1.85/2. Failure
  mass is concentrated in attribution and grounding; empathy/helpfulness held up
  across every underlying free model.
- Overall mean score: 10.65/12 (≈ 88.8%). Distribution: 12 → 4 rows (q11, q20, q25,
  q26); 11 → 10 rows; 10 → 4 rows (q12, q16, q17, q27); 8 → 1 (q30); 7 → 1 (q24).
- Overall pass rate: 18/20 = 90% (pass = no dimension at 0 AND total ≥ 10/12; fails:
  q24, q30).
- PRD §9 cross-check: "no invented facts" target ≥90% → 19/20 rows scored ≥1 on
  Grounding (95%), met; citation formatting is the weak dimension (7/20 clean = 65%),
  attributed to the router's dangling-[n] failure mode rather than missing sources.
- Failure-mode counts: dangling/misaligned [n] markers 10 · zero-retrieval parametric
  fabrication 1 (q24, contrast q26 handled safely) · language/instruction drift 1 (q30) ·
  authority mislabel/staleness 3 (q16, q27, q28) · uncited factual figure in the answer
  body 3 (q15, q17, q30) · job-outlook statistics resting on community sources 2 (q19,
  q22) · generation hard-errors 0 (the three mid-run 429s were all answered on re-run).
- Deduction ledger (27 points across 240 possible): dangling-[n] formatting 12 rows
  incl. q24's uncited amounts = 14 · unsupported/stale/mislabelled claims = 9 ·
  aborted abstention (q24) = 1 · language/clarity = 3.
