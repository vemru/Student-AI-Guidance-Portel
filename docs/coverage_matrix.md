# Coverage matrix — route × level × region

Offline snapshot of the current ChromaDB index (414 chunks, 85 source ids) joined to
`config/sources.yaml`, `config/verified_facts.yaml` and
`config/official_publishers.yaml`. Run it with:

```
.venv/bin/python evals/coverage.py
```

The script exits non-zero while any cell is below target. It does not call a search
API or an LLM and does not change the index.

## Target

Each of the 48 cells (6 route families × 4 levels × 2 regions) needs:

- at least **2 passages** (indexed chunks), and
- at least **1 distinct publisher**.

A cell with 1 passage, or 0 passages, is below target. "Passage" means one chunk,
not one distinct fact. A chunk from one source with `level: any` counts once in each
level it covers.

**Do not add other states' pages for a Gujarat student.** Gujarat cells are filled
only by sources with `region: IN-GJ`. Pages for Telangana, Karnataka, Maharashtra or
any other state answer a different jurisdiction question; they cannot stand in for
Gujarat guidance. All-India sources (regulators, national boards, central
departments) may serve both regions.

## How a source is assigned to a cell

- Region: index `region` field, else config `region`, else config `country`. `IN`
  and country-IN library entries go to all-India; `IN-GJ` goes to Gujarat. Foreign
  sources are outside this matrix.
- Publisher: index `publisher`, else config `publisher`, else the registrable host
  looked up in `config/official_publishers.yaml`.
- Route: topic `college`/`admission`/`general` → academic; `vocational` or
  ITI/craftsmen in id/title → vocational/ITI; `diploma` level or diploma/polytechnic/
  polycet in id/title → technical/diploma; `open_school` or NIOS/open school → open
  schooling; `professional_qualification`/`licensing` → professional bodies;
  `career`/`job_outlook`/`government_exam`/`skills` → work/skills. Scholarship,
  finance, visa, recognition, language-test and scam topics are cross-cutting and
  are not counted as a route.
- Level: `any` → all four; `ug` → after Class 12; `diploma` → after Class 10 and
  current diploma; `working` → graduate; `school` → after Class 10 and after Class 12.

Caveat: `level: any` is coarse. It credits, for example, the Sardar Patel University
B.Com prospectus under "after Class 10" and "current diploma", which a human would
not call a good match. Counts are therefore an upper bound, not a quality score.
Publisher names are not normalised across host aliases, but every current India
source has either a publisher field or an allowlist entry.

## Current counts

Format: `passages/publishers`. `OK` = meets target, `LOW` = below target.

### All-India

| Route family | After Class 10 | After Class 12 | Current diploma | Graduate |
|---|---|---|---|---|
| Academic (school/degree) | 11/4 OK | 68/8 OK | 11/4 OK | 11/4 OK |
| Technical/diploma | 3/3 OK | 1/1 LOW | 3/3 OK | 1/1 LOW |
| Vocational/ITI | 1/1 LOW | 1/1 LOW | 1/1 LOW | 1/1 LOW |
| Open schooling | 77/1 OK | 77/1 OK | 77/1 OK | 77/1 OK |
| Professional bodies | 9/2 OK | 9/2 OK | 9/2 OK | 9/2 OK |
| Work/skills | 5/3 OK | 5/3 OK | 5/3 OK | 5/3 OK |

### Gujarat

| Route family | After Class 10 | After Class 12 | Current diploma | Graduate |
|---|---|---|---|---|
| Academic (school/degree) | 3/1 OK | 3/1 OK | 3/1 OK | 3/1 OK |
| Technical/diploma | 1/1 LOW | 1/1 LOW | 1/1 LOW | 1/1 LOW |
| Vocational/ITI | 0/0 LOW | 0/0 LOW | 0/0 LOW | 0/0 LOW |
| Open schooling | 0/0 LOW | 0/0 LOW | 0/0 LOW | 0/0 LOW |
| Professional bodies | 0/0 LOW | 0/0 LOW | 0/0 LOW | 0/0 LOW |
| Work/skills | 0/0 LOW | 0/0 LOW | 0/0 LOW | 0/0 LOW |

**22 of 48 cells meet target; 26 are below target.** Gujarat academic cells pass only
because one PDF (Sardar Patel University B.Com prospectus) supplies three passages
from one publisher; they are numerically OK but thin. The only Gujarat sources in
the index are `in-gj-spu-ug-prospectus` and `in-gj-acpdc-diploma-admissions`.

## What is missing

| Region | Route | Levels | Shortfall |
|---|---|---|---|
| all-India | Technical/diploma | after Class 12, graduate | 1 passage from TG POLYCET only; need a second passage/publisher at these levels |
| all-India | Vocational/ITI | all four | 1 passage from DGT CTS only; need at least one more |
| Gujarat | Technical/diploma | all four | 1 passage from ACPDC only; need a second passage or publisher |
| Gujarat | Vocational/ITI | all four | empty |
| Gujarat | Open schooling | all four | empty |
| Gujarat | Professional bodies | all four | empty |
| Gujarat | Work/skills | all four | empty |

Filling a route with one official source at `level: any` and two extractable passages
would clear all four levels of that route. That is why the proposal list below is
short.

## Proposed official sources — proposed — needs human approval

Found by web search/fetch on 26 Nov 2026. Titles, publishers and dates are as shown
by the official page or search result. **None has been added to
`config/sources.yaml`, `config/official_publishers.yaml` or the index.** The human
must check robots.txt, extraction length, level and region before adding any of them.

| # | Title | Publisher | Date shown | URL | Cell(s) it would fill |
|---|---|---|---|---|---|
| 1 | ITI Admission — online admission system | Directorate of Employment and Training, Government of Gujarat | page last updated 1 May 2026 | https://itiadmission.gujarat.gov.in/ | Gujarat × vocational/ITI × all four levels |
| 2 | About Directorate of Employment & Training | Directorate of Employment and Training, Government of Gujarat | page last updated 6 Nov 2026 | https://det.gujarat.gov.in/Home/AboutDET | Gujarat × vocational/ITI and work/skills × all four levels |
| 3 | About Gujarat State Open School | Gujarat State Open School, under GSEB, Government of Gujarat | no date on page (GSEB est. 1972; site footer 2026) | https://gsos.org.in/about.php | Gujarat × open schooling × all four levels |
| 4 | First Year Diploma — ACPDC admission support | Admission Committee for Professional Diploma Courses, Gujarat | no date on page (2026 admission cycle) | https://acpdc.gujarat.gov.in/first-year-diploma.html | Gujarat × technical/diploma × all four levels (second passage; new host) |
| 5 | About Us — Technical Examination Board | Technical Examination Board, Government of Gujarat | search result 13 May 2026; page says updated 12 Aug 2024 | https://teb.gujarat.gov.in/about-us | Gujarat × technical/diploma × after Class 10 and current diploma (certificate/post-diploma) |
| 6 | Gujarat Skill Development Mission | Gujarat Skill Development Mission, Government of Gujarat | page last updated 30 Oct 2026 | https://skills.gujarat.gov.in/ | Gujarat × work/skills × all four levels |
| 7 | Western India Region Chapters (Ahmedabad Chapter) | Institute of Cost Accountants of India | no date on page (footer 2026) | https://icmai.in/ClntAbout/WIRCChapters | Gujarat × professional bodies × all four levels |
| 8 | Ahmedabad Branch of WIRC | Institute of Chartered Accountants of India | no date on page (footer 2026) | https://www.icai.org/overview/branch/WIRC/2?mod=3 | Gujarat × professional bodies × all four levels (second publisher) |
| 9 | Approval Process Handbook 2024-25 to 2026-27 | All India Council for Technical Education | published 7 Dec 2023 | https://aicte.gov.in/sites/default/files/APH%20Final.pdf | all-India × technical/diploma × after Class 12 and graduate |
| 10 | Creating Career Pathways through Academic Equivalence (NIOS–DGT) | Directorate General of Training, Ministry of Skill Development and Entrepreneurship | page last updated 26 Nov 2026; FAQ/brochure uploaded 2 Jul 2026 | https://dgt.gov.in/en/CTS/NIOS_DGT_scheme | all-India × vocational/ITI × after Class 10, after Class 12, current diploma |

Notes on weak candidates: #4 and #8 are directories/portal pages, not yet checked for
extractable guidance text. #5 is a board profile, not an admission rule page. #7 and
#8 establish a Gujarat chapter but may not explain the route; prefer a branch page
that describes the course or student support if one passes extraction. #9 is older
than the 2026-27 approval cycle and needs a date check before it is used for facts.
