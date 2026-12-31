# TradeFlow AI: continuation PRD v6

Status: original proposal, 23 December 2026. Replaces the scope of PRD v5.2. Owner: Muhammad Ghiffari.

**Current implementation:** PRs #5–#7 are merged. The system is a modular monolith: Next.js, FastAPI API and worker, PostgreSQL data and job queue, LangGraph `PostgresSaver`, and an HTTP CEISA simulator with optional standalone file persistence. The PostgreSQL audit log is append-only and hash-chained; protect an exported checkpoint independently. See [README](../README.md), [audit notes](audit-v6.md), and [progress](PROGRESS.md) for current behavior and limits.

The `olm-ocr-cipl-v2` adapter is optional: `OLMOCR_TYPED_MODEL` defaults to empty. When set, text pages use that model and scan/photo pages use `OLMOCR_MODEL`; the public demo uses `stub`. Mocked tests cover routing decisions and the synthetic golden corpus contains 36 pages. Live GPU measurements of accuracy, cost and latency for golden/routing have not been run, and the golden labels are not independently verified. The findings and targets below describe the original proposal and do not describe current behavior unless stated.

## 1. Goal
A person can upload three shipping documents, correct what the system is unsure about, approve, submit to the CEISA simulator, and see the full history. It works on one small server, and every number in the README can be reproduced.

**Portfolio goal:** show a complete agent workflow with human approval, a private local mode, and an honest evaluation of a QLoRA fine-tune.

## 2. Historical baseline before v6
Checked on commit `main` of 26 July 2026; these findings are not a current status report.

| # | Finding | Where |
|---|---|---|
| F1 | Submission always sends an empty declaration: `extracted_data: dict = {}` | `apps/api/src/tasks/submit_tasks.py` |
| F2 | The submitter calls `/api/v1/submit`; the simulator only serves `/openapi/document`. `ceisa_client.py` has the right path but is not used by the submit task | `services/ceisa_svc.py`, `services/ceisa_client.py`, `apps/simulator/main.py` |
| F3 | Paused reviews are kept in process memory (`MemorySaver`), so a restart or a second process loses them | `apps/api/src/ai/graph.py` |
| F4 | `12.500,75` is read as `1250075.0`, 100 times too large | `services/ocr_engine_svc.py`, failing test in `tests/test_ocr_engine_svc.py` |
| F5 | Document type is guessed from letters in the file name: `sample.pdf` contains "pl" and becomes a packing list | `routers/batches.py`, `_infer_doc_type` |
| F6 | The accuracy test compares the ground truth with itself, so it always passes | `eval/test_ocr_accuracy.py` |
| F7 | The 90.59% score is not valid. The notebook rewrites ground truth before scoring, and gives full marks for partial matches. Some of the rewritten values are the model's own mistakes, such as container number "1" | `tools/kaggle/nb4_eval.ipynb`, `nb0`, `nb3` |
| F8 | The rejection predictor is trained on random numbers, and one task feeds it fixed values | `nb5_xgboost.ipynb`, `tasks/ocr_tasks.py` (`assess_risk`) |
| F9 | Admin analytics returns fixed numbers | `routers/admin.py` |
| F10 | `packages/agents` (3,378 lines) holds a second pipeline that the API never imports | `packages/agents/src` |
| F11 | The fine-tuned model is not called: the code sends the base model name | `ai/nodes/extract.py`, `OLM_BASE_MODEL` |
| F12 | 14+ containers are defined for local work; the laptop has 8 GB RAM | `docker-compose.yml` |
| F13 | 6 of 36 backend unit tests fail, and the suite needs 7 environment variables set by hand | `apps/api/tests` |
| F14 | A 53 MB `llamacpp.zip`, `paddle.log` and `frontend-error.*` are committed; `hf-space` is a broken submodule | repo root |
| F15 | The published adapter is intact but reads worse than its base model: 39 of 54 fields right against 47 of 54, on 6 documents. Training put labels on the prompt and image tokens, so about 4% of the trained tokens were the answer | `nb3_olm_finetune.ipynb`, details in `finetune/HASIL-CEK-V1.md` |

Worth keeping: the LangGraph flow with a human step, the field schema `CEISAFields`, the rule engine, the conflict logic in `ocr_conflict_svc.py`, the simulator, the review and upload pages, two synthetic three-document sets in `eval/integration_fixtures`. The v1 adapter is kept only as a record; v2 is trained again from the base model.

## 3. Architecture decision
**Modular monolith, with a job table in PostgreSQL.** Not microservices, and not a separate event bus.

| Option | Why / why not |
|---|---|
| Keep the microservices | One developer, no independent scaling need, will not run on the laptop, and most bugs above sit at service borders |
| Event-driven with a broker | Adds Redis or Kafka for a few jobs per minute. The job table gives retries and ordering without it |
| **Modular monolith (chosen)** | One codebase, clear module borders, one database transaction for "save approval + queue job + write audit". A module can still be split out later |

| Before | v6 |
|---|---|
| Keycloak + Supabase JWT + NextAuth | Email and password in the API, Argon2 hash, HttpOnly session cookie |
| Celery + Redis | `jobs` table and `src/worker.py` |
| Supabase client, PostgREST, proxy | SQLAlchemy on PostgreSQL |
| MinIO | A folder on disk, path in `STORAGE_DIR`, files named by SHA-256 |
| Surya, PaddleOCR, MinerU, vLLM containers | PDF text layer first; scanned pages go to the chosen provider |
| ChromaDB | Not needed in v6. HS search returns in v6.1 on pgvector |
| Polygon anchoring | Hash-chained audit log in PostgreSQL |
| XGBoost on synthetic data | Rule-based readiness score that lists its reasons |
| Prometheus, Grafana, cloudflared | Structured logs and `/health` |

## 4. Users and flow
**Operator** (one role in v6; an `admin` can also create users).

1. Sign in.
2. Upload a bill of lading, a packing list and an invoice, choosing the type of each file.
3. The worker extracts fields. The page shows progress.
4. The operator sees each field with its value, source page, and reason if it needs checking.
5. The operator corrects and approves.
6. The system submits to the simulator and shows queued, accepted or rejected with the reason.
7. The history page lists every step: who, when, before, after.

## 5. Requirements

### Must have (v6.0)
| ID | Requirement | Accepted when |
|---|---|---|
| R1 | Accept PDF, PNG, JPG up to 20 MB, checked by content | A renamed `.exe` is refused; the user picks the document type |
| R2 | Extract the `CEISAFields` schema through one provider interface: `stub`, `gemini`, `ollama`, `olmocr` | The provider changes with one setting; tests use `stub` |
| R3 | Private mode (`EXTRACTION_PROVIDER=ollama`) makes no outside network call | A test blocks outside sockets and the flow still finishes |
| R4 | Parse Indonesian and English number formats | `12.500,75`, `12,500.75`, `12500.75` all give `12500.75`; `1.234` is flagged as ambiguous |
| R5 | Compare values across the three documents and with the rules | Different package counts block approval until resolved |
| R6 | Any missing, conflicting or rule-breaking field needs a person | No path reaches submission without approval |
| R7 | An unfinished review survives a restart | Kill and restart both processes; the review opens with the same data |
| R8 | The approved version is what gets submitted | The simulator receives the approved B/L number, weight and value |
| R9 | A retry never creates a second submission | Two identical submit calls give one record |
| R10 | Append-only, hash-chained audit log | Changing one row makes `python -m src.modules.audit.verify` fail |
| R11 | Users see only their company's batches | Cross-company access returns 404 in tests |
| R12 | Honest evaluation | See section 6 |
| R13 | Runs with 3 containers (`db`, `api`, `worker`) plus the web app and simulator, under 2 GB RAM without a local model | Measured with `docker stats`, saved in `docs/evidence/` |

### Later (v6.1)
HS code search with pgvector on the official tariff list, once a usable source is confirmed; e-mail notice; XLSX packing lists.

### Not building
Real CEISA connection, vessel tracking, blockchain, automatic retraining, WhatsApp, mobile app, multi-language UI.

## 6. Evaluation
**Data.** Three groups, never mixed:
- `train`: 400 fictional documents from `finetune/make_data.py`. No real carrier documents.
- `dev`: 60 fictional documents with layouts, labels and names that are not in `train`. Used to choose settings.
- `smoke`: the 2 synthetic three-document sets, for end-to-end tests only.
- `test`: at least 20 documents made for this purpose, never used in training, labelled by hand by the owner. Fictional companies only.

**Labels.** `eval/ground_truth/v6.json`, typed from the source PDF, checked twice, SHA-256 recorded before any model runs.

**Scoring.**
- Exact match after normalising for: B/L number, container numbers, dates, weights, money, package count, HS code.
- Text similarity (ANLS, cut-off 0.5) for names, addresses, vessel and ports.
- No substring credit. A missing value counts as wrong. A made-up value for an empty field counts as wrong and is also reported on its own.

**Report.** `eval/results/<date>-<commit>.json` and a table comparing: base olmOCR, fine-tuned v2, Gemini, and local Ollama. State the number of documents beside every score. If the fine-tune does not beat the base model, say so.

### Results known on 24 December 2026
v2 was trained and scored; read `finetune/HASIL-V2.md`. Scores are fields right, on fictional documents.

| Set | Base olmOCR | v2 |
|---|---|---|
| `dev`, 60 typed documents | 567/660 | **642/660** |
| `smoke`, 6 typed documents | 60/66 | 61/66 |
| Handwritten, 5 documents (`finetune/handwritten`) | 44/55 | 43/55 |

When explicitly configured, v2 is used for typed pages; scanned or photo pages route to the base model and require human review. The 5 handwritten documents count toward the 20 `test` documents; the owner checked their labels before the models ran.

## 7. Risks
| Risk | Response |
|---|---|
| v2 is not better than the base | Ship the base model and publish the comparison. It is still a valid result |
| Local model on 8 GB is slow or weak | Use it for text-layer PDFs only; say so in the README |
| Free Gemini limits change | Provider interface, plus the stub for the public demo |
| Rights to the 8 carrier PDFs are unclear | Do not show them in the public demo. Use the fictional test set |
| Tax and customs formats change | Check NPWP (16 digits) and HS formats against the tax and customs offices' own pages before changing a rule; record the link in `docs/DECISIONS.md` |

## 8. Done means
All R1–R13 pass, CI is green on `main`, a public demo runs with fictional data, the README shows only supported numbers, and a three-minute demo video exists.
