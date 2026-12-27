# TradeFlow v6 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the hackathon build into one small application that takes three shipping documents from upload to a simulated customs submission, with human approval and an honest evaluation.

**Architecture:** One FastAPI codebase with modules, run as `api` and `worker`. PostgreSQL holds data, jobs, LangGraph checkpoints and the audit log. Next.js is the interface and the simulator stands in for CEISA.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2, LangGraph with a PostgreSQL checkpointer, PyMuPDF, Next.js 16, PostgreSQL 17, pytest, Playwright.

**Spec:** `docs/PRD-v6.md`

## Global Constraints
- Every rule in `CLAUDE.md` applies to every task.
- No more than 3 backend containers. No GPU service in `docker-compose.yml`.
- Tests run with no network and no API key, using `EXTRACTION_PROVIDER=stub`.
- Public demo data uses fictional companies only.

## Review Focus
- A rotated or image-only PDF: the batch ends in "needs review" with a reason, not in a blank success. (Task 5)
- The same file uploaded twice in one batch: refused with a clear message. (Task 4)
- The operator edits a field in two browser tabs: the older version is refused, not silently saved. (Task 7)
- The simulator times out twice and then succeeds: one submission, one history entry per attempt. (Task 8)
- The worker dies while holding a job: the job is picked up again after its lease ends. (Task 3)

---

### Task 1: Clean baseline
**Files:** Delete `llamacpp.zip`, `paddle.log`, `frontend-error.html`, `frontend-error.txt`, `verify-fixes.sh`, `README_FIXES.md`, `update_model_id.py`, the `hf-space` entry; Modify `.gitignore`, `apps/api/tests/conftest.py`, `.github/workflows/ci.yml`

- [ ] Tag the old state: `git tag v5.2-hackathon && git push origin v5.2-hackathon`
- [ ] Set test values for the 7 required settings in `conftest.py` before `src` is imported
- [ ] Run `uv run pytest -q --ignore=tests/integration`. Expected now: 6 failures, all assertion failures, no settings errors. Write each failure and its cause in the pull request
- [ ] Remove the 90.59% badge and claim from `README.md` and `docs/E2E_Runbook.md`. Write "Evaluation is being redone" in their place, with a link to F7 in the PRD
- [ ] Reduce CI to one workflow: ruff, pytest, web typecheck, web build. Remove the deploy workflows
- [ ] Commit `chore: clean baseline before v6`

### Task 2: One number parser
**Files:** Create `apps/api/src/modules/extraction/numbers.py`; Test `apps/api/tests/extraction/test_numbers.py`

**Interfaces:** Produces `parse_number(text: str) -> ParsedNumber` with `value: Decimal | None` and `ambiguous: bool`

- [ ] Write the failing test
```python
@pytest.mark.parametrize("text,value,ambiguous", [
    ("12.500,75", "12500.75", False), ("12,500.75", "12500.75", False),
    ("12500.75", "12500.75", False), ("11,603.000", "11603.000", False),
    ("1.234", "1234", True), ("1,234", "1234", True), ("USD 9 750,00", "9750.00", False),
    ("", None, False), ("N/A", None, False), ("-5", None, False)])
def test_parse_number(text, value, ambiguous): ...
```
- [ ] Implement. When both separators appear, the last one is the decimal mark
- [ ] Replace `_as_float`, `_to_float` and the weight parsing in `ocr_engine_svc.py`, `ai/nodes/extract.py` and `fallback_ocr.py`. An ambiguous number marks the field for review
- [ ] Commit `fix: parse Indonesian and English numbers`

### Task 3: PostgreSQL only
**Files:** Create `apps/api/src/db.py`, `src/migrate.py`, `src/worker.py`, `src/modules/jobs.py`, `packages/db/migrations/20261224_006_v6_core.sql`; Modify `docker-compose.yml`; Test `tests/test_jobs.py`

**Interfaces:** Produces `enqueue(session, kind: str, payload: dict, unique_key: str) -> UUID`, `claim(session, worker_id: str, lease_seconds: int = 300) -> Job | None`, `finish(session, job_id)`, `fail(session, job_id, error: str)`

- [ ] Start from a fresh v6 schema, because there is no production data to keep: `users`, `companies`, `batches`, `documents`, `fields`, `reviews`, `submissions`, `jobs`, `audit_log`
- [ ] Tests against a real PostgreSQL: two workers never claim the same job; an expired lease is claimed again; 5 failures move the job to `dead`; the same `unique_key` gives one job
- [ ] Reduce `docker-compose.yml` to `db`, `api`, `worker`, `simulator`, `web`
- [ ] Commit `feat: single database and job table`

### Task 4: Intake
**Files:** Create `src/modules/intake/{service,routes,storage}.py`; Modify `apps/web/src/app/(dashboard)/upload/page.tsx`; Test `tests/intake/test_upload.py`

- [ ] Tests: content check refuses a renamed file; 20 MB limit; the document type comes from the form (`sample.pdf` sent as invoice stays an invoice); a duplicate SHA-256 in a batch is refused; files are stored as `<sha256>` under `STORAGE_DIR`
- [ ] Implement, then delete `_infer_doc_type` and the MinIO code
- [ ] Commit `feat: safe upload with explicit document type`

### Task 5: Extraction providers and the graph
**Files:** Create `src/modules/extraction/{schema,service,graph}.py`, `providers/{base,stub,gemini,ollama,olmocr}.py`; Delete `packages/agents`, `src/ai/mock_llm.py`, and the unused OCR service folders in `apps/`; Test `tests/extraction/`

**Interfaces:** Produces `class Provider(Protocol): async def extract(self, pages: list[Page]) -> Extraction`; `Extraction.fields: dict[str, FieldValue]`; `FieldValue(value, page: int | None, reason: str | None)`

- [ ] Move useful pieces out of `packages/agents/src/validators` first; list in the pull request what was kept and what was dropped
- [ ] Tests: both synthetic sets in `eval/integration_fixtures` pass through `stub`; an image-only PDF without a vision provider ends in review with the reason `no_text_layer`; a provider timeout ends in review, not in a crash; an invalid JSON reply is retried once and then flagged
- [ ] Test for R3: with `EXTRACTION_PROVIDER=ollama`, opening any socket other than localhost fails the test
- [ ] `olmocr` takes the model name from `OLMOCR_MODEL`. Use the base model until Task 11 decides about v2; do not use the v1 adapter
- [ ] Compile the graph with a PostgreSQL checkpointer and stop before the review step
- [ ] Commit `feat: one extraction interface with a private local mode`

### Task 6: Validation and readiness
**Files:** Create `src/modules/validation/{service,rules}.py`; Test `tests/validation/`

**Interfaces:** Produces `validate(batch: BatchData) -> list[Finding]`; `Finding(rule_id, severity, fields, message)`

- [ ] One passing and one failing test for each rule in `packages/db/validation_rules.json`; check rule CV004 (NPWP) against the tax office's current format first
- [ ] Cross-document tests: package count, gross weight (1%), B/L number, container numbers
- [ ] Replace the predictor and the readiness score with: `blocked` if any error is open, otherwise `ready`, with the list of findings. Delete the XGBoost code
- [ ] Commit `feat: rule checks across the three documents`

### Task 7: Sign-in and review
**Files:** Create `src/modules/auth/`, `src/modules/review/`; Modify `apps/web/src/app/review/[batchId]/page.tsx`, `batches/[id]/page.tsx`; Delete the Keycloak and NextAuth code; Test `tests/review/`

**Interfaces:** Produces `approve(batch_id, version: int, user) -> Review`; a review stores the full approved field set and its SHA-256

- [ ] Tests: no session gives 401; another company's batch gives 404; five wrong passwords lock sign-in for 15 minutes; approving an old `version` gives 409; editing after approval clears the approval; approval with an open error is refused
- [ ] Restart test for R7: approve after both processes were stopped and started
- [ ] Commit `feat: reviewed data has a version and an owner`

### Task 8: Submission
**Files:** Create `src/modules/declaration/{service,payload,client}.py`; Delete `services/ceisa_svc.py`, `tasks/`; Test `tests/declaration/`

- [ ] Tests against the real simulator app in-process: the received body has the approved B/L number, gross weight and CIF value; the path is `/openapi/document`; two submit calls give one record; the `GATEWAY_TIMEOUT` case ends accepted with one submission; a rejection shows the simulator's reason
- [ ] Reuse `ceisa_client.py` for the HTTP part
- [ ] Commit `feat: submit exactly what was approved`

### Task 9: Audit log
**Files:** Create `src/modules/audit/{service,verify}.py`; Modify `apps/web/src/app/(dashboard)/audit/page.tsx`; Test `tests/audit/`

- [ ] Each row stores the SHA-256 of its content and of the row before it. Upload, extraction, edit, approval, submission and result each write one row in the same transaction as the change
- [ ] Tests: the database user cannot update or delete a row; `python -m src.modules.audit.verify` finds a changed row
- [ ] Delete `blockchain_svc.py`, `contracts/`, `packages/blockchain`
- [ ] Commit `feat: tamper-evident history`

### Task 10: Interface pass and end-to-end test
**Files:** `apps/web/src/`, `apps/web/e2e/happy-path.spec.ts`, `apps/web/e2e/rejected.spec.ts`

- [ ] Remove pages with no real data behind them: analytics, simulator controls, vessel. Every number shown comes from the database
- [ ] Playwright: both integration sets from sign-in to final status
- [ ] Check with Chrome DevTools: no console errors, keyboard-only review works, layout holds at 390 px and 1440 px
- [ ] Commit `feat: complete operator flow`

### Task 11: Evaluation and fine-tune v2
**Files:** Use `finetune/` as delivered; Create `eval/{score,run}.py`, `eval/tests/test_score.py`; the owner supplies `eval/ground_truth/v6.json`; Delete `eval/test_ocr_accuracy.py`, `eval/run_eval.py`, `tools/kaggle/nb0*`, `nb1*`, `nb3*`, `nb4_eval.ipynb`

**Interfaces:** Consumes `finetune/score.py` (`judge`, `score`) and `finetune/schema.py` (`KEYS`, `prompt`, `fit`). The `olmocr` provider must import the same prompt and image size.

- [ ] Run `pytest -q finetune/test_kit.py`. `eval/score.py` reuses the same rules for all providers and adds text similarity for names
- [ ] **Owner:** create 20 or more fictional test documents and label them by hand before any model sees them. The agent must not write or correct these labels
- [ ] The training run is started by the owner on Kaggle with `finetune/tradeflow-olmocr-v2.ipynb`. Read `finetune/HASIL-V2.md` if it exists; do not start a run from this session
- [ ] Log every run in `finetune/EXPERIMENTS.md`: change, reason, dev result
- [ ] Final test: score the owner's test set once. v2 ships only if more fields are right and no more values are invented; otherwise the base model ships
- [ ] Run Gemini and Ollama on the same test set. Save raw outputs and scores in `eval/results/`
- [ ] Publish `olm-ocr-cipl-v2` with a full model card, and mark v1 as replaced
- [ ] Commit `feat: reproducible evaluation and fine-tune v2`

### Task 12: Release
**Files:** `README.md`, `docs/evidence/`, `docs/DECISIONS.md`, `compose.prod.yaml`

- [ ] Deploy `api`, `worker`, `simulator`, `web` and `db` on the VPS behind HTTPS, with daily database backups and one test restore
- [ ] The public demo uses `stub` or a capped Gemini key, resets each night, and says it is a simulation
- [ ] README: problem, 60-second demo, architecture picture, results table with document counts, limits, how to run
- [ ] Record memory use (R13) and tag `v6.0.0`
