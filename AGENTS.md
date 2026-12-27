# TradeFlow AI: agent instructions (v6)

TradeFlow reads import shipping documents (bill of lading, packing list, commercial invoice), lets a person check every uncertain field, and submits a customs declaration to a **simulator** of CEISA 4.0. It has never been connected to the real customs system.

This file replaces the v5.2 agent instructions. If it conflicts with `docs/TradeFlow_PRD_v5.2.md`, `docs/TradeFlow_SRS_v5.2.md`, `docs/TradeFlow_SDD_v5.2.md` or `TASKS.md`, this file and `docs/PRD-v6.md` win. The v5.2 files are background only.

## Read first
1. `docs/PRD-v6.md`: what to build and what was cut.
2. `docs/superpowers/plans/2026-12-23-tradeflow-v6.md`: the tasks. Do them in order, one task per branch.

## Architecture: modular monolith
- `apps/api`: one FastAPI codebase, run as two processes: `api` and `worker`.
- `apps/web`: Next.js 16. `apps/simulator`: stands in for CEISA, kept separate because it plays an outside system.
- PostgreSQL 17 is the only data service: tables, job queue, LangGraph checkpoints, audit log.
- Business code lives in `apps/api/src/modules/<name>/`: `intake`, `extraction`, `validation`, `review`, `declaration`, `audit`, `auth`.
- A module may import another module only through its `service.py`. No module reads another module's tables.
- Background work is a row in `jobs`, claimed with `SELECT ... FOR UPDATE SKIP LOCKED`. Do not add Celery, Redis, Kafka or a second service without a decision in `docs/DECISIONS.md`.

## Rules that must hold
1. A declaration is submitted only after a signed-in person approves that exact version of the data. Any edit after approval cancels the approval.
2. The submitted payload is built from the approved data in the database, never from an empty or default dict.
3. The audit log is append-only. No code path updates or deletes rows in `audit_log`.
4. Validation rules come from `packages/db/validation_rules.json`.
5. A failed or missing value is `null` plus a reason. Never fill in a guess, a default or a sample value.
6. All settings go through `apps/api/src/config.py`. No secrets in the repo, in logs or in test files.
7. Numbers are parsed only by `modules/extraction/numbers.py`.

## Honesty rules for metrics
- Never edit ground truth to match model output. `eval/ground_truth/v6.json` changes only by hand, by the owner, from the source PDF.
- Never evaluate on a document whose labels or images were used in training.
- A number may appear in the README only if a file in `eval/results/` from a run on this commit supports it.
- Do not reuse any accuracy, acceptance-rate or time-saved number from the v5.2 docs. They were targets or are not reproducible.
- A test must call the code it claims to test. Comparing expected data with itself is not a test.

## Commands
```bash
cd apps/api && uv sync --extra dev
uv run pytest -q
uv run ruff check .
docker compose up -d db && uv run python -m src.migrate
uv run python ../../scripts/local_db.py start   # the same without Docker: prints DATABASE_URL; also stop, url
uv run uvicorn src.main:app --reload
uv run python -m src.worker
cd apps/web && pnpm dev
pytest -q finetune/test_kit.py
```
If a command above does not exist yet, the plan task that creates it says so.

## Working style
- One task, one branch, one pull request. Write the failing test first.
- Prefer deleting code to adding it. No new dependency for something the standard library or an installed package does.
- Before saying a task is done, run its commands and paste the output.
- The owner's laptop has 8 GB RAM and no usable GPU. Never start vLLM, Surya, MinerU or PaddleOCR locally. Training and GPU evaluation run on Kaggle; read `finetune/PANDUAN-FINETUNE.md` first. Do not use the v1 adapter.
- Ask before: deleting data, force-pushing, changing a rule above, or spending money.

## Active Handoff Index
One line per session, newest first. Read the file before you go on with that work.
- `docs/handoff/2026-12-25-v6-demo-online.md` | Status: v6 is on `v6/end-to-end` with green CI and pull request 3 open; the pages of the online demo failed on Vercel and the fix is written, not proven | Next step 1: commit and push the `INTERNAL_API_URL` fix, then see the `online-demo` job green and `/upload` open on the Vercel preview.
