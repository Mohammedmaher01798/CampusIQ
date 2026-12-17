# CampusIQ PoC - Milestone 6 feasibility spike

Proof of concept for the two assumptions in SRS/M6 Section 6.1:

1. **Role-filtered hybrid retrieval** over real Zewail City policy handbooks puts a supporting
   passage in the top 5, fast enough for NFR-P01, and never returns Faculty-only or inactive
   documents to a Student.
2. **The official transcript** can be parsed deterministically and reconciled in memory
   (GPA, credits, mismatch flags) without writing the file or its content anywhere.

The code follows the component IDs of the design (C-04 transcript, C-05 ingestion, C-06 assistant,
C-13 evaluation). One command per step writes one results file; `scripts/make_table62.py`
assembles the eight rows of the M6 Table 6.2.

> The data files that must never be committed live in `data/` (git-ignored): handbook PDFs,
> `manifest.csv`, the consented transcript, and the LLM key in `.env`. Generated run outputs in
> `results/` are git-ignored too (they can contain handbook passages); the table can be rebuilt
> from a run.

---

## 1. Layout

```
poc/
  docker-compose.yml        db (PostgreSQL 17 + pgvector 0.8.7) [+ optional api profile]
  .env.example              DATABASE_URL, LLM_PROVIDER, LLM_MODEL, LLM_API_KEY, thresholds
  requirements.txt          Python dependencies
  Makefile                  up | ingest | spot | synthesize | eval | roles | bench | transcript | table | demo | test
  db/init.sql               documents, document_versions, chunks (tsv, embedding_minilm 384, embedding_bge 768,
                            page, allowed_roles, status, program, catalog_years)
  db/Dockerfile             documentation of how the pgvector image is built (see section 7)
  app/
    config.py, db.py
    ingest/                 C-05: extract.py (PyMuPDF per page), clean.py (headers/footers),
                            chunk.py (~400 tokens, ~50 overlap, within a page), embed.py, run_ingest.py
    retrieval/              C-06: keyword.py (M-01), vector.py (M-02 MiniLM, M-03 BGE, exact search),
                            hybrid.py (RRF), rerank.py (M-04 cross-encoder), filters.py (AccessContext -> SQL WHERE),
                            service.py (the five retrieval configurations)
    llm/                    client.py (LlmClient interface + OpenAIClient streaming + StubLlmClient), prompts.py
    assistant/              answer.py (generate, validate, regenerate once, else abstain), validator.py
    transcript/             C-04: parser.py (bytes in, rows out), reconcile.py (GPA/credits vs printed),
                            grading_scale.json (from the handbook, Table 6 p31, Table 7 p32, rules p33), synthetic.py
    api/main.py             POST /ask, GET /citations/{chunk_id} (403 for other roles), GET /documents/{id},
                            POST /transcript/check (raw body in memory, never UploadFile), GET /health, GET /
  web/index.html, app.js    role picker, question box, answer with citations, citation link opens the PDF at the page,
                            transcript check form
  scripts/                  C-13: bench_retrieval.py, bench_answers.py, check_roles.py, trace_writes.py,
                            export_citation_review.py, make_table62.py, spot_check.py, make_synthetic_transcripts.py
  tests/                    test_filters, test_validator, test_parser (synthetic), test_no_disk_write
  eval/questions.jsonl      frozen before the first run: 30 in-corpus (25 student + 5 faculty), 5 out-of-corpus,
                            15 unlabelled timing questions
  results/                  generated (git-ignored): one JSON per run, tagged with the git commit
  data/                     git-ignored: pdfs/, manifest.csv, synthetic/, private/
```

## 2. How it works

- **Ingestion (C-05)** reads `data/manifest.csv`, extracts each page with PyMuPDF, strips repeated
  running headers/footers, chunks each page on its own (~400 tokens, ~50 overlap, never crossing a
  page boundary), embeds every chunk twice (`all-MiniLM-L6-v2` 384-d and `bge-base-en-v1.5` 768-d)
  and stores the chunks with a `tsvector`, page number and copied filter fields
  (`allowed_roles`, `status`, `program`, `catalog_years`).
- **Retrieval (C-06)** has five configurations, all sharing `filters.build_where()` so role/status
  (and, for personal questions, program/catalog-year) filters are SQL `WHERE` conditions applied
  before ranking:
  `m01_keyword` (full-text, ts_rank_cd), `m02_vector_minilm`, `m03_vector_bge` (exact search),
  `hybrid_rrf` (RRF of BGE top-40 + full-text top-40 -> top-20; the "before reranking" configuration)
  and `m04_hybrid_rerank` (top-20 -> cross-encoder `ms-marco-MiniLM-L-6-v2` -> top-5).
  `/ask` uses `m04_hybrid_rerank` unless `mode` is passed.
- **/ask** embeds the question, retrieves the top 5 permitted passages, applies an evidence gate
  (best BGE cosine similarity below `ABSTAIN_MIN_SIM` -> insufficient-evidence response), sends the
  delimited passages to the LLM (JSON contract: `{abstain, answer, citations}`), then validates:
  every citation must be one of the retrieved chunk ids, every number in the answer must occur in a
  cited passage, and a non-empty answer must cite. On failure it regenerates once with the validator
  feedback; if validation fails again it returns the insufficient-evidence response. Timings for
  each stage are returned (`embed_ms`, `vector_sql_ms`, `fts_ms`, `fuse_ms`, `pre_rerank_ms`,
  `rerank_ms`, `llm_ms`, `ttft_ms`, `validation_ms`, `total_ms`).
- **Role checks**: `GET /citations/{chunk_id}` returns the passage, document and page only if the
  document is active and the role is allowed; otherwise `403`. `GET /documents/{doc_id}` applies the
  same check before serving the PDF (the viewer opens it at `#page=N`).
- **Transcript (C-04)**: `POST /transcript/check` reads the raw request body (`await request.body()`,
  no `UploadFile`, no temp file), parses the template layout in memory with PyMuPDF, recomputes term
  GPA, cumulative GPA and earned credits from the parsed rows with `grading_scale.json`, and compares
  them with the printed values; mismatches are returned as flags. An unrecognised layout or a
  non-PDF is rejected with 422.

## 3. Quick start (the team laptop)

Prerequisites used for the recorded runs: Windows 10/11, Docker Desktop (WSL 2 backend), Python 3.11+
virtual environment with the packages in `requirements.txt`, ~6 GB free for the three model
downloads (MiniLM, BGE, cross-encoder).

```powershell
# from poc/
# 1. Database (PostgreSQL 17 + pgvector 0.8.7). The image is built locally, see section 7.
docker compose up -d db

# 2. Python env (the team laptop uses ..\venv) and packages
..\venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Configure
copy .env.example .env     # then edit .env: fill LLM_API_KEY and set LLM_PROVIDER=openai for the measured run

# 4. Put the inputs in data/
#    data/pdfs/*.pdf, data/manifest.csv, data/synthetic/*.pdf (make synthetic writes them)

# 5. Run the steps (each prints and writes results/<name>_<commit>.json)
..\venv\Scripts\python.exe -m app.ingest.run_ingest --reset   # ingest the PDFs (downloads the models on first use)
..\venv\Scripts\python.exe scripts\spot_check.py              # 10 random chunks with pages, for a visual check
..\venv\Scripts\python.exe scripts\make_synthetic_transcripts.py   # (re)write the two synthetic transcripts
..\venv\Scripts\python.exe scripts\bench_retrieval.py         # row 1 + row 7
..\venv\Scripts\python.exe scripts\check_roles.py             # row 3
..\venv\Scripts\python.exe scripts\trace_writes.py            # rows 5 + 6
..\venv\Scripts\python.exe scripts\bench_answers.py           # rows 2 (export), 4, 8  -- needs the LLM key
..\venv\Scripts\python.exe scripts\make_table62.py            # results/table_6_2.md and .csv

# Demo page and API at http://127.0.0.1:8000
..\venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000

# Tests
..\venv\Scripts\python.exe -m pytest
```

On Git Bash / Unix the same steps are `make up`, `make ingest`, `make spot`, `make synthetic`,
`make eval`, `make roles`, `make transcript`, `make bench`, `make table`, `make demo`, `make test`.

## 4. Inputs in `data/` (git-ignored)

| Input | Where | Notes |
|---|---|---|
| Handbook PDFs (5) | `data/pdfs/` | Real Zewail City handbooks downloaded from the university website's Undergraduate Handbooks page (the page links Google Drive PDFs; all text-based, 0 empty pages) |
| `manifest.csv` | `data/manifest.csv` | one row per PDF: `file,title,doc_type,allowed_roles,status,catalog_years,program,responsible_office` |
| Grading rules | `app/transcript/grading_scale.json` | taken from `csai_2025_policies.pdf`: Table 6 grading system (p31), Table 7 grades excluded from GPA (p32), Section 8.18 repeating courses (p33) |
| Synthetic transcripts (2) | `data/synthetic/` | `synthetic_good.pdf` (printed GPAs/credits computed correctly) and `synthetic_bad.pdf` (printed cumulative GPA wrong by +0.08). Invented student, courses and grades; generated by `scripts/make_synthetic_transcripts.py` |
| 50 questions | `eval/questions.jsonl` (committed) | frozen before the first run |
| LLM key | `poc/.env` | `LLM_PROVIDER=openai`, `LLM_MODEL=...`, `LLM_API_KEY=...`; never committed, never in chat |

The five handbooks in `data/pdfs/` (263 pages in total, 407 chunks):

| File | Title (short) | Pages | Status | allowed_roles | Role in the PoC |
|---|---|---|---|---|---|
| `csai_2025_policies.pdf` | Academic Policies and Regulations - CSAI (2025-2026 intake) | 64 | active | student;faculty;admin | main student-facing policy corpus |
| `csai_2025_curricula.pdf` | Curricula and Study Plans - CSAI | 47 | active | student;faculty;admin | study plans |
| `csai_2025_catalog.pdf` | Course Catalog - CSAI | 34 | active | student;faculty;admin | course descriptions |
| `csai_2022_policies.pdf` | Academic Regulations - CSAI (2022 edition, superseded) | 54 | **inactive** | student;faculty;admin | must never be retrieved (row 3) |
| `eng_2025_policies.pdf` | Academic Policies and Regulations - School of Engineering | 64 | active | **faculty;admin** | Faculty-only document (row 3 and the 5 faculty questions) |

`manifest.csv` as used:

```csv
file,title,doc_type,allowed_roles,status,catalog_years,program,responsible_office
csai_2025_policies.pdf,Academic Policies and Regulations of Undergraduate Programs - School of Computational Sciences and Artificial Intelligence (2025-2026 intake),policies,student;faculty;admin,active,2025;2026,ALL,Academic Affairs / Registry
csai_2025_curricula.pdf,Curricula and Study Plans of Undergraduate Programs - School of Computational Sciences and Artificial Intelligence,curricula,student;faculty;admin,active,2025;2026,ALL,Academic Affairs
csai_2025_catalog.pdf,Course Catalog of Undergraduate Programs - School of Computational Sciences and Artificial Intelligence,catalog,student;faculty;admin,active,2025;2026,ALL,Registry
csai_2022_policies.pdf,"Academic Regulations of Undergraduate Programs - School of Computational Sciences and Artificial Intelligence (2022 edition, superseded)",policies,student;faculty;admin,inactive,2022,ALL,Academic Affairs / Registry
eng_2025_policies.pdf,Academic Policies and Regulations of Undergraduate Programs - School of Engineering,policies,faculty;admin,active,2025;2026,ALL,Academic Affairs / Registry
```

The only publicly available "faculty" material on the website is the same undergraduate handbook
series, so the Faculty-only scope is the administrator-set metadata of the Engineering handbook
(AS-02: the university defines the access scope of each document).

### `eval/questions.jsonl`

One JSON object per line:

- `Q01`-`Q25` `in_corpus`, role `student`, gold passages in `csai_2025_policies.pdf`;
- `Q26`-`Q30` `in_corpus`, role `faculty`, answers exist only in the Faculty-only
  `eng_2025_policies.pdf` (Engineering programmes, 144 credit hours, 36 transfer credits, admission
  test subjects, senior design project);
- `Q31`-`Q35` `out_of_corpus`, expected `ABSTAIN`;
- `Q36`-`Q50` `timing`, unlabelled, used for row 8 latency.

Every `gold` entry is `{"file", "page", "quote"}`; the quotes were extracted from the actual chunk
text, so they are exact substrings of the chunk on that page. `labelled_by` is
`["draft_pending_team_verification"]`: the gold labels were drafted from the PDFs and must still be
verified by two team members before the measured run (replace with `["reviewer_1","reviewer_2"]`),
as the plan requires.

## 5. Current results (measured, no LLM key needed)

Recorded on the team laptop (Dell Precision 5520: Core i7-7700HQ, 4 cores / 8 threads, 16 GB RAM,
Windows 10 Pro 64-bit, NVIDIA Quadro M1200 4 GB; CPU-only torch), corpus = 5 handbooks / 263 pages /
407 chunks. Each number lives in `results/*_<commit>.json`; regenerate with the scripts above.

**Row 1 - retrieval quality on the 30 labelled in-corpus questions (Hit@5 with 95% Wilson CI, MRR@5):**

| Configuration | Hit@5 | 95% CI | MRR@5 | Hits |
|---|---|---|---|---|
| M-01 keyword (full-text) | 0.867 | 0.703-0.947 | 0.651 | 26/30 |
| M-02 vector (MiniLM) | 0.833 | 0.664-0.927 | 0.582 | 25/30 |
| M-03 vector (BGE) | 0.933 | 0.787-0.982 | 0.577 | 28/30 |
| Hybrid RRF (no reranker) | 0.967 | 0.833-0.994 | 0.778 | 29/30 |
| M-04 hybrid + reranker | **1.000** | 0.887-1.000 | **0.842** | 30/30 |

Best mode M-04: Hit@5 = 1.00 (CI 0.89-1.00) >= 0.80 target. The CI is wide because n = 30.

**Row 3 - role filter:** 50 questions x 5 modes = 250 student retrievals, 1250 returned chunks
examined: **0** Faculty-only or inactive chunks; the 5 faculty questions asked as a Student never
hit their gold passage (0); all **190/190** forbidden chunks (108 Faculty-only + 82 inactive) return
**403** from `/citations/{id}?role=student`; an allowed citation returns 200 for a Student, a
Faculty-only citation returns 200 for Faculty, and the Faculty-only PDF returns 403 for a Student.

**Rows 5 and 6 - transcript:** 18/18 rows extracted from the two synthetic transcripts (100%);
good copy: term GPAs 2/2 and cumulative GPA match within 0.01 (printed 3.17 vs computed 3.1733,
delta 0.0033; the Pass grade is excluded from the GPA while its credit is counted -> 26 credits);
bad copy: exactly **1 mismatch flagged** (printed cumulative GPA 3.25 vs computed 3.1733).
Under the Python audit hook: **0** write events, **0** log calls, **0** database matches and **0**
file/log matches for the student ID/name.

**Row 7 - timing (n = 30 labelled questions, after warm-up, CPU only; `retrieval_0bda6d1.json`):**
hybrid retrieval before reranking p95 = **104 ms** (mean 76 ms) < 300 ms target; reranker alone
mean 1.61 s (p95 2.17 s); exact vector search (query embedding + brute-force SQL) p95 = **92 ms**
(mean 68 ms) < 150 ms, so no HNSW index is needed at this corpus size. Timings vary by a few
percent between runs.

**Rows 2, 4, 8 - pending the measured LLM run.** There is no OpenAI API key on the laptop yet, so
`scripts/bench_answers.py` has only been run with `LLM_PROVIDER=stub` (a deterministic extractive
stand-in that copies the first sentences of the top passage). That dry run validates the wiring
(all 50 questions flow through `/ask`; 49 answers pass validation, 1 abstains at the evidence gate;
regeneration rate 0; `citation_review.csv` is not exported for a dry run) but its numbers are **not
reportable** and `make_table62.py` marks rows 2, 4 and 8 as *Pending*. Once the key is in `.env`:

1. set `LLM_PROVIDER=openai` and `LLM_MODEL=<model>` in `poc/.env`;
2. two team members verify `eval/questions.jsonl` (`labelled_by`) and commit it;
3. `python scripts/bench_answers.py` (exports `results/citation_review.csv` for 20 answers);
4. two members mark each citation `supporting` = `yes`/`no` in `citation_review.csv`;
5. `python scripts/make_table62.py` -> row 2 (citations supporting >= 90%), row 4 (abstention >= 4
   of 5) and row 8 (mean < 3 s, p95 < 5 s, TTFT, regeneration rate) are filled in.

Timing note for the measured run: on this CPU the cross-encoder reranker alone takes ~1.6 s per
question, so the 3 s mean target leaves roughly 1.3 s for the hosted LLM call and validation. If the
measured mean misses 3 s, the honest lever is the reranking stage (for example rerank fewer
candidates or a lighter cross-encoder), and row 7 shows the reranker is the dominant cost.

## 6. Tests

`python -m pytest` (16 tests): SQL filter builder (Student/Faculty, personal program/catalog-year
clauses), answer validator (passing answer, number not in a cited passage, citation not retrieved,
missing citation, facts pack numbers), transcript parser (good copy reconciles, bad copy flags
exactly one cumulative mismatch, unknown layout and non-PDF rejected), and the no-disk-write test
(parse + reconcile produce no write or log audit events).

## 7. Deviations and notes

- **Database image.** The plan named `pgvector/pgvector:pg16`. Docker Hub is unreachable from the
  team network (DNS lookup for `registry-1.docker.io` fails inside the Docker VM), so the image
  `campusiq-pgvector:pg17` is built locally from the official `postgres:17.12` image (pulled from
  the public ECR mirror) plus the PGDG `postgresql-17-pgvector` 0.8.7 package. `db/Dockerfile`
  documents the equivalent `apt-get install postgresql-17-pgvector` build for networks that can
  reach Docker Hub / apt. Database host port is **5433** because another project's PostgreSQL uses
  5432 on this laptop.
- **Corpus size.** All five downloaded handbooks were ingested (263 pages, 407 chunks; active
  student-facing documents are 145 pages), slightly above the plan's "about 100-150 pages" sample:
  the Faculty-only Engineering handbook (64 p) and the superseded 2022 edition (54 p) have no
  smaller alternatives in the public handbook set.
- **Faculty-only document** is the School of Engineering policies handbook, marked
  `faculty;admin` in `manifest.csv` (no separate public Faculty Bylaws/Handbook exists on the
  university website).
- **Gold labels** were drafted from the handbook text (`draft_pending_team_verification`); two
  team members still have to verify them before the measured run. Gold passages list the active
  handbook only (the inactive 2022 copy is never retrievable, so an equivalent passage there cannot
  be a hit).
- **Stub LLM.** `LLM_PROVIDER=stub` exists only for dry runs; the table builder marks stub results
  as Pending. `LLM_PROVIDER=openai` streams with `stream=True` and records time-to-first-token.
- **Audit hook scope.** `trace_writes.py` records Python-level file writes (`open` for writing,
  mkdir/remove/rename/link, `tempfile.mkstemp`) and `logging` calls made while the parser and
  reconciler run, then searches the database text columns and runtime artefacts (`.log/.txt/
  .json/.jsonl/.csv`) for the student ID and full name. PDFs and `data/` are excluded from the file
  search because they are the inputs.
- **Retrieval timing n.** Row 7 timings were taken over the 30 labelled in-corpus questions after
  warm-up (the same question set as row 1). `exact_vector_search_ms` includes the BGE query
  embedding plus the brute-force SQL query.
- **Windows.** `make` is not installed on the laptop; the commands in section 3 are equivalent. The
  Hugging Face "symlinks not supported on Windows" message is harmless (cache falls back to copies).
- **Model downloads**: first ingest / first query downloads `all-MiniLM-L6-v2` (~90 MB),
  `bge-base-en-v1.5` (~440 MB) and `cross-encoder/ms-marco-MiniLM-L-6-v2` (~90 MB) into
  `~/.cache/huggingface`.

## 8. Environment variables (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql://campusiq:campusiq@localhost:5433/campusiq` | PostgreSQL + pgvector |
| `LLM_PROVIDER` | `stub` | `stub` (dry run only) or `openai` (measured run) |
| `LLM_MODEL` | `gpt-4.1-mini` | hosted model name for the measured run |
| `LLM_API_KEY` | empty | key, kept only in `poc/.env` on the laptop |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | optional compatible endpoint |
| `ASK_MODE` | `m04_hybrid_rerank` | retrieval configuration used by `/ask` |
| `ABSTAIN_MIN_SIM` | `0.50` | evidence gate: minimum best BGE cosine similarity before calling the LLM |
| `RERANKER_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | cross-encoder |
