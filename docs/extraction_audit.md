# PDF extraction audit — NIOS prospectus

## What changed

`app/extract.py` fetches PDF bytes into a temp file, runs `pdftotext -layout`,
and returns text plus a title from the source config (or the URL). HTML sources
still use trafilatura. `clean_garbled_text()` drops cells whose words are mostly
legacy-font transliteration and keeps the clean English cells beside them.
`ingest.py` applies the cleaner to PDF text only and logs low-text warnings.

## Chunk counts

| | Total in index | NIOS chunks |
|---|---:|---:|
| Before | 353 | 15 |
| After | 414 | 76 |

Only `in-nios-open-school-prospectus` was re-ingested. Its 15 old chunks were
replaced by 76 chunks from the full 144-page PDF (151,591 chars after cleaning).
No other source was touched.

## Samples

Before (start of the old `in-nios-open-school-prospectus_0`):

```
2 Admission izos'k f'k{kkfFkZ;ksa ds lewgksa dh vko';drkvksa dh iw£r ds To cater to the needs of diverse groups of fy, ,uvkbZvks,l o"kZ Hkj pkj LVªheksa esa vkWu&ykbu learners, NIOS offers Online Admissions izos'k djkrk gSA ...
```

After (start of the new `in-nios-open-school-prospectus_0`):

```
Prospectus Secondary and Senior Secondary Courses (Academic) NATIONAL INSTITUTE OF OPEN SCHOOLING (An autonomous Institution under Department of School Education & Literacy, Ministry of Education, Government of India) A-24-25, Institutional Area, Sector-62, NOIDA-201309, Uttar Pradesh Learner Support Centre Toll ...
```

Check on all 76 new chunks: 0 exotic legacy markers (`£ ª ¡ Ø è { } | ~ ^`),
0 occurrences of `izos'k`, `f'k{kk`, `vkSj`, `fofHkUu` or `gSA`, and no chunk
under 100 chars. Each chunk keeps `source_url`, `fetched_at`, `embed_model`
and the other source metadata.

## Low-text flags

- NIOS PDF after cleaning: no page under 100 chars (`low_text_report` returned
  an empty list); no chunk under 100 chars.
- Other sources previously flagged by `--check` with under 300 body chars
  (reported earlier, not re-fetched during this change):
  `germany-daad-programs` (293), `in-pib-financial-fraud-helpline` (210),
  `in-nic-report-financial-fraud` (72). They were not re-ingested.

## Commands run

```
.venv/bin/python ingest.py --check --only in-nios-open-school-prospectus
  -> 151591 chars extracted | OK
.venv/bin/python ingest.py --only in-nios-open-school-prospectus
  -> Indexed 76 chunks; total chunks in database: 414
.venv/bin/python -m pytest tests/test_extract.py tests/test_phase2.py -q
  -> 14 passed
```
