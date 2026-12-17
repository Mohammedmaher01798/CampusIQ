# CampusIQ PoC - convenience targets (Unix/Git Bash make).
# On Windows without make, run the python commands shown after each target from poc/.
PY ?= python

.PHONY: up down ingest spot synthetic eval roles bench transcript table demo test

up:            ## start PostgreSQL + pgvector (docker compose up -d db)
	docker compose up -d db

down:          ## stop the database container
	docker compose down

ingest:        ## read data/manifest.csv, embed and index the PDFs in data/pdfs/  (python -m app.ingest.run_ingest --reset)
	$(PY) -m app.ingest.run_ingest --reset

spot:          ## show 10 random chunks with their page for a visual check (python scripts/spot_check.py)
	$(PY) scripts/spot_check.py

synthetic:     ## write data/synthetic/synthetic_good.pdf and synthetic_bad.pdf (python scripts/make_synthetic_transcripts.py)
	$(PY) scripts/make_synthetic_transcripts.py

eval:          ## row 1 + row 7: retrieval benchmark (python scripts/bench_retrieval.py)
	$(PY) scripts/bench_retrieval.py

roles:         ## row 3: role filter + 403 citation checks (python scripts/check_roles.py)
	$(PY) scripts/check_roles.py

bench:         ## rows 2/4/8: answers through /ask with the configured LLM (python scripts/bench_answers.py)
	$(PY) scripts/bench_answers.py

transcript:    ## rows 5 + 6: in-memory transcript check under an audit hook (python scripts/trace_writes.py)
	$(PY) scripts/trace_writes.py

table:         ## build results/table_6_2.md and .csv (python scripts/make_table62.py)
	$(PY) scripts/make_table62.py

demo:          ## serve the API and the one-page demo at http://127.0.0.1:8000 (python -m uvicorn app.api.main:app --port 8000)
	$(PY) -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000

test:          ## run the unit tests (python -m pytest)
	$(PY) -m pytest
