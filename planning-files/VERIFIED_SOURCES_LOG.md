# Verified Sources & Fact Locators Log

Maintained manually by Vamshi Ramesh Rudra. The coding agent must never invent or edit entries in this file.

## Official Domain & Tenant Prefix Confirmations

| Host / Prefix | Confirmed By | Date | Verification Chain |
| :--- | :--- | :--- | :--- |
| `gujacpc.admissions.nic.in` (`/`) | Vamshi Ramesh Rudra | 2026-10-23 | Official Government of Gujarat / Directorate of Technical Education / NIC portal header & footer verified in browser; links directly to `gujaratindia.gov.in` and `dte.gujarat.gov.in`. |
| `acpc.gujarat.gov.in` (`/`) | Vamshi Ramesh Rudra | 2026-10-23 | Linked directly twice from the live DOM of `[https://dte.gujarat.gov.in/](https://dte.gujarat.gov.in/)` (Commissionerate of Technical Education, Government of Gujarat). |
| `cdnbbsr.s3waas.gov.in` (`/s35938b4d054136e5d59ada6ec9c295d7a/`) | Vamshi Ramesh Rudra | 2026-10-23 | Exact NIC S3WaaS tenant bucket linked from `[https://gujacpc.admissions.nic.in/instructions-guidelines-diploma/](https://gujacpc.admissions.nic.in/instructions-guidelines-diploma/)` row `30.05.2026 — Eligibility for Diploma to Degree Admission`. |

---

## Pathway: Gujarat `Diploma` -> `Undergraduate` (`ACPC`)

### 1. `pathway` / `admission.rules` (`effective_academic_year: "cycle_independent"`)
- **Source URL:** `[https://acpc.gujarat.gov.in/assets/uploads/media-uploader/notification-for-d-to-d-engineering-dated-280220241709646209.pdf](https://acpc.gujarat.gov.in/assets/uploads/media-uploader/notification-for-d-to-d-engineering-dated-280220241709646209.pdf)`
- **Raw File SHA-256:** `5b7a56b51b18ead6040c56b67608f8e55822b435eb053144489f2e15e6ad9c7d` (8,364,613 bytes)
- **Publisher:** Education Department, Government of Gujarat / ACPC
- **Document Identity:** Notification No. `GH/SH/2024/09/PVS/102020/61/S`, dated 28th February, 2024 (*Diploma in Engineering Courses to Bachelor of Engineering and Technology Courses (Regulation of Admission and Payment of Fees) Rules, 2024*).
- **Note on 2025 Amendment (`notification-d-to-d-engineering-dated-070320251741858261.pdf`, SHA-256 `3571b595f55a160063e70a19b0ceaef09619258e929eb1e5e3d6ad5aa7130d9d`):** Notification No. `NO.GH/SH/18/2025/PVS/102020/61/S` (dated 7th March, 2025) amends only Rule 5(1) para A, Rule 5(2) para B, and Rule 12 part A(1) to replace `"in immediate previous academic year"` with `"in any academic year"` and delete clause (ii) / previous-year priority. None of the fields in `admission.rules` are altered by the 2025 amendment, and the Gazette rules remain in force across cycles until amended, so `admission.rules` is recorded as `cycle_independent` citing the 2024 principal rules PDF.
- **Verified By:** Vamshi Ramesh Rudra (visual inspection of rendered PDF pages) on 2026-10-23.
- **Value Locators:**
  - `branch_mapping: "any"` — Page 6, Rule 7 (*"a candidate who has passed the qualifying examination from any discipline shall be eligible for the admission in any discipline of degree engineering"*).
  - `requires_entrance_exam: true`, `accepted_entrance_exams: ["DDCET"]` — Pages 5–6, Rule 5 & Pages 9–10, Rule 12 (merit list prepared on the basis of DDCET score).
  - `entry_semester: 3` — Page 1 preamble & Page 6, Rule 6 (*"Second Year (Third Semester)"*).
  - `reserved_categories: ["SC", "ST", "SEBC", "EWS"]` — Pages 6–7, Rule 8(1) (Government seat reservation categories for candidates of Gujarat origin). Note: Page 7, Rule 9 establishes a 5% horizontal seat reservation for Persons with Benchmark Disabilities (at least 40% disability), not a qualifying marks cutoff.
  - **Unmodeled Rule 5 & Rule 8 Conditions (Surfaced as `unmodeled_conditions`):** Passing qualifying Diploma from an AICTE-approved institution situated in Gujarat State (or 5% All-India quota under Rule 5 A(iii)), DDCET appearance if unstated, supporting certificates, and Gujarat-origin requirement for reserved seats under Rule 8(1).

### 2. `pathway` / `admission.marks` (`effective_academic_year: "2026-2027"`)
- **Source URL:** `[https://cdnbbsr.s3waas.gov.in/s35938b4d054136e5d59ada6ec9c295d7a/uploads/2026/05/202605301060006752.pdf](https://cdnbbsr.s3waas.gov.in/s35938b4d054136e5d59ada6ec9c295d7a/uploads/2026/05/202605301060006752.pdf)` (linked from `[https://gujacpc.admissions.nic.in/instructions-guidelines-diploma/](https://gujacpc.admissions.nic.in/instructions-guidelines-diploma/)` row `30.05.2026 — Eligibility for Diploma to Degree Admission`)
- **Raw File SHA-256:** `d97330b23cdb00717464e20cf4b8fde45bbdc13b0bb35ab922fa713b5ede201a` (121,430 bytes)
- **Publisher:** Admission Committee for Professional Courses (ACPC), Gujarat
- **Effective Academic Year Decision:** `2026-2027` (Document body mandates `DDCET 2026` and is published on the Session 2026 instructions table dated `30.05.2026`; internal title line carries a `2024-25` header typo).
- **Verified By:** Vamshi Ramesh Rudra (visual inspection of rendered PDF) on 2026-10-23.
- **Value Locators:**
  - `min_marks_percent_default: 45.0` — Page 1, D2D Engineering section (*"ઓપન કેટેગરી ના વિદ્યાર્થીઓ એ ૪૫ %"* / Open category candidates 45%).
  - `min_marks_percent_reserved: 40.0` — Page 1, D2D Engineering section (*"અનામત કેટેગરી ના વિદ્યાર્થીઓ એ ૪૦ %"* / Reserved category candidates 40%). Because the 1-page notice uses the generic phrase "reserved category" without enumerating categories inline, the engine evaluates students in `reserved_categories` scoring 40%–45% as `potentially_eligible` and advises them to confirm both the marks relaxation and their reservation eligibility with ACPC without asserting a legal link between Rule 8(1) and the marks relaxation.
  - `min_marks_percent_pwd`: Omitted (not sourced in either document).
