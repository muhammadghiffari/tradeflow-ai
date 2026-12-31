# Progress v6

Built on the branch `v6/end-to-end`, local only until 25 December 2026, then pull request [3](https://github.com/muhammadghiffari/tradeflow-ai/pull/3). The task blocks and final-check tables below are historical snapshots from December 2026, not the present state. A "not run" was true when its task ended. For the state after PRs #5–#7, see the update immediately below and [audit-v6.md](audit-v6.md).

## Update after PRs #5–#7

PRs [#5](https://github.com/muhammadghiffari/tradeflow-ai/pull/5), [#6](https://github.com/muhammadghiffari/tradeflow-ai/pull/6), and [#7](https://github.com/muhammadghiffari/tradeflow-ai/pull/7) are merged. Their backend, web, Compose and online-demo checks passed on the PRs. Those checks are not a live GPU evaluation or proof of a real CEISA integration.

- Extraction preserves ambiguous leading decimals for human correction; CV015–CV017 check package families, net/gross weight and currency evidence. See `tests/extraction/test_checks.py` and `tests/validation/test_rules.py`.
- Optional CV018 reconciles supported item rows; optional CV019 uses an operator-supplied, dated BTKI reference. The worker renews leases, and the simulator can persist state and rejects conflicting AJU reuse. See [audit notes](audit-v6.md) for limits and test paths in `apps/api/tests`.
- Audit verification exports and compares independently stored checkpoints. Compact review is opt-in with versioned human approval; the full view is the default. The routing evaluator compares base, adapter and current policies on matched successful golden batches.
- The golden corpus contains 36 synthetic pages; mocked routing tests do not establish live-model performance. Its labels have not been independently reviewed. Live GPU runs of the new golden and routing evaluations remain outstanding. The older final-model benchmark described below is a separate, unfinished task.

The PR checks above are historical evidence for those PRs, not a claim that every later commit has passed CI. Documentation-only updates need their own checks.

## Setup: done
- Clone, push address `PUSH-DIMATIKAN`, handover pack and 12 project skills: commit `b7269f8`.

## Task 1, clean baseline: done, 6 old tests still fail

- Deleted: `llamacpp.zip`, `paddle.log`, `frontend-error.html`, `frontend-error.txt`, `verify-fixes.sh`, `README_FIXES.md`, `update_model_id.py`, the broken `hf-space` gitlink, and every workflow except `ci.yml`. History keeps them.
- 90.59% badge and claim replaced by "Evaluation is being redone". The unsupported "INSW 100%" badge and claim went with it.
- CI: ruff, pytest (PostgreSQL 17 service), web typecheck, web build. **Not run**: nothing is pushed, and the web steps were not run locally either.

Slim environment used for the baseline (not the full dependency list; `pyproject.toml` is trimmed in Task 3), run in `apps/api`:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/Scripts/python.exe pytest pytest-asyncio pytest-mock ruff fastapi python-multipart slowapi pydantic pydantic-settings "python-jose[cryptography]" httpx structlog supabase boto3 opentelemetry-sdk opentelemetry-api prometheus-fastapi-instrumentator "sentry-sdk[fastapi]"
uv pip install --python .venv/Scripts/python.exe celery kombu redis pymupdf pdfplumber langgraph langchain-core asyncpg langchain-google-genai langchain-openai
.venv/Scripts/python.exe -m pytest -q --ignore=tests/integration -p no:cacheprovider
```

Result: before the `conftest.py` change, collection stopped with `7 validation errors for Settings`. After it: `6 failed, 30 passed`. No test was skipped for a missing package. `tests/integration` was not run (needs live services).

| Failing test | Cause |
|---|---|
| `test_ai_nodes_extract.py::test_extraction_node_reraises_unknown_exceptions` | The node catches every `Exception` per document and marks it for fallback, so nothing is re-raised. The mock is also stale (next row). |
| `test_ai_nodes_extract.py::test_extraction_node_combines_data_correctly` | The node now calls `primary_llm.with_fallbacks(...).with_structured_output(...)`; the test mocks only `with_structured_output`, so `ainvoke` is a plain `MagicMock`, the `TypeError` is swallowed and `combined_data` stays empty. |
| `test_config.py::test_gemini_api_key_from_env` | Stale test: `GEMINI_API_KEY` is a `SecretStr`, the test compares it with a `str`. |
| `test_ocr_engine_svc.py::test_extract_ceisa_fields_from_text_for_cipl_fields` | Real bug F4: `12500.75` is read as `1250075.0`. Task 2 fixes it. |
| `test_storage_service.py::test_minio_bucket_created_private` | The test assumes the MinIO backend; the default is `supabase`. |
| `test_storage_service.py::test_upload_document_streams_bytes_to_minio` | Same: it takes the Supabase path and the client is not initialised. |

`ruff check .` in `apps/api` reports 35 errors in the old code, so the CI ruff step is red until the old modules are removed.

## Task 2, one number parser: done

- `apps/api/src/modules/extraction/numbers.py`; `_as_float`, `_to_float`, `_to_int` and the weight parsing of the three old modules now use it. Ambiguous or unsafe numbers send the batch to review.
- Proof (in `apps/api`, slim env of Task 1): `python -m pytest -q --ignore=tests/integration` gives `5 failed, 63 passed`. The 5 are the Task 1 failures other than F4, which is fixed. `ruff check src/modules tests/extraction`: `All checks passed!`
- Still parsing numbers on their own, in code that Task 5 removes: `validation_rules_svc._as_float`, `ocr_conflict_svc._normalize_value`, `risk.py`, `_field_format_valid` and the two backfill scripts.
- Limit: in packing-list table rows a space separates columns, so space-grouped thousands are not read there. Numbers that the language model itself returns are not re-parsed by this task.

## Task 3, PostgreSQL only: done; Docker not started

- One database (`packages/db/migrations/20261224_006_v6_core.sql`), `src/db.py`, `src/migrate.py`, the job table (`src/modules/jobs.py`), `src/worker.py`, the audit writer (`src/modules/audit/service.py`), and `scripts/local_db.py` for a PostgreSQL 17 without Docker.
- Proof (in `apps/api`): `uv run pytest -q` gives `82 passed in 25.20s`, with no skips and no warnings, on a real PostgreSQL 17.12. `uv run ruff check .`: `All checks passed!` The failing tests of Task 1 went away with the modules they tested.
- `docker-compose.yml` has `db`, `api`, `worker`, `simulator`, `web`. `docker compose config -q` accepts it. **Not run**: no image was built and no container was started.
- `parse_number` now also reads `(500)`, `−500` and `–500` as negative, so the value is `null`.

Kept for later tasks (not imported by the app yet):

| Kept | For |
|---|---|
| `services/ceisa_client.py`, `services/ceisa_auth.py` | Task 8. `ceisa_auth.py` still keeps its token in Redis, which is no longer installed |
| `services/ocr_conflict_svc.py`, `services/validation_rules_svc.py`, with their tests | Tasks 5 and 6. They log with the standard library now |
| `CEISAFields`, moved to `modules/extraction/schema.py` | Task 5 |
| `modules/extraction/numbers.py` | Task 5 |
| `packages/agents/src/validators`, `utils/pib_builder.py`, `state.py` | Tasks 5 and 8 |

Dropped (history has them): in `apps/api/src` the folders `ai`, `auth`, `routers`, `scripts`, `tasks`, `utils`, the file `dependencies.py`, and the services azure_quota, blockchain, ceisa_svc, hs, ingest, insw_check, notification, ocr_engine, predictor; `packages/agents` graph and nodes; the four OCR service folders in `apps/`; v5 migrations and seeds; `infra/`; all old files in `scripts/`; `docker-compose.integration.yml`; `LOCAL_SERVICES.md`.

Until later tasks: the API has only `/health`, the web app has no working sign-in (Task 7), and the rule "an ambiguous number sends the batch to review" (D15) has no caller, because the old pipeline that applied it is gone (Task 5). README and the v5.2 guides still describe the old setup.

## Task 4, intake: done

- `POST /api/batches`, `GET /api/batches`, `GET /api/batches/{id}`, `GET /api/batches/{id}/documents/{doc_id}/file` in `src/modules/intake`. `_infer_doc_type` and the MinIO code had already gone with Task 3.
- Proof (in `apps/api`): `uv run pytest -q` gives `132 passed in 39.32s`, 50 of them in `tests/intake`. `uv run ruff check .`: `All checks passed!`
- Web: `pnpm --filter web typecheck` and `pnpm --filter web build` pass, the first time in v6. 13 dependencies that nothing used are gone, and `next-env.d.ts` and `*.tsbuildinfo` are git-ignored.
- Also run by hand with `next start`, the real API and PostgreSQL, with a fictional user in place of sign-in: three PDFs of 15 MB through the web address gave 201 in 0.8 s, and the upload page showed the API's refusal of a renamed file.
- Until Task 7 every `/api/batches` call answers 401, and the batch, review and dashboard pages still call the old `/api/v1` addresses.
- **Not run**: the new `uploads` volume in Docker (`docker compose config -q` accepts it).

## Task 5, extraction and private mode: done; no real model was run

- Providers `stub`, `gemini`, `ollama`, `olmocr` behind one interface; `EXTRACTION_PROVIDER` chooses. Plain code in `modules/extraction/checks.py` checks every answer. LangGraph with the PostgreSQL checkpointer stops before `submit`. `GET /api/batches/{id}/fields`.
- Proof (in `apps/api`): `uv run pytest -q` gives `368 passed in 93.66s (0:01:33)`. `uv run ruff check .`: `All checks passed!`
- After an independent review (fix round 1, D44 to D50): `uv run pytest -q` gives `500 passed in 75.59s (0:01:15)`, ruff clean.
- Private mode (R3): `tests/extraction/test_private_mode.py` runs upload, worker and review in its own process against a small fake Ollama on 127.0.0.1, with proxy variables set to an outside address. Only this computer was contacted. The worker program alone, with a leaking provider and a leaking thread, is also stopped; this test fails when the worker does not install the guard.
- Checks on the saved answers of `finetune/results`, on the 60 dev documents with a clean text layer: all 18 v2 mistakes are flagged. For the base model 91 of 93 are flagged and 2 pass (it was 87 and 6). 22 right v2 values are flagged for an ambiguous date or number, the same 22 as before the label checks. The label words were written with these layouts in view, so other layouts will give more flags. This does not measure real documents.
- **Not shown**: a real Ollama, Gemini or olmOCR call. Steps for Ollama are in `docs/HUMAN.md`. The new settings in `docker-compose.yml` pass `docker compose config -q` and were not started.
- The guard covers the `api` and `worker` processes. It cannot see child processes, native code with its own sockets, the web app, or what the Ollama program does itself.

`packages/agents` is deleted (history has it, last in `fd9e092`).

| Kept, rewritten in `checks.py` | Dropped |
|---|---|
| Container shape and cleaning, currency list, date formats | Padding a 6-digit HS code with `00`, dates that guess day or month, the container check digit (D27), port code list, NPWP and NIB shapes (rules, Task 6), the second rule engine, `pib_builder.py` with its defaults (`USD`, `IDJKT`, `00000000`), `state.py` |

## Task 6, validation and readiness: done

- `src/modules/validation`: `validate(batch)` gives the findings, `readiness(findings, batch)` gives `blocked` or `ready`. `GET /api/batches/{id}/validation`, own company only.
- The rules, limits and severities are in `packages/db/validation_rules.json`, which is read again for every check.
- Proof (in `apps/api`): `uv run pytest -q` gives `432 passed in 108.88s (0:01:48)`, 68 of them in `tests/validation`. `uv run ruff check .`: `All checks passed!`
- The happy set is `ready`. The rejected set is `blocked` by exactly the four mistakes its ground truth names: package count, CIF, HS code, NIB.
- **Not active**: CV009 (vessel and voyage are read from one document only) and CV010 (ETD and ETA are not read).
- **Form only, no lookup**: HS codes against BTKI (CV001) and port codes against UN/LOCODE (CV011). No official list is in the repo.
- Deleted: `validation_rules_svc.py`, `ocr_conflict_svc.py` (it compared several OCR engines, and v6 has one provider), their tests, `nb5_xgboost.ipynb`. README and the v5.2 guides still mention XGBoost.

## Task 7, sign-in and review: done

- `src/modules/auth`: sign-in, sign-out, sessions, lock after five wrong passwords, `POST /api/users` for an admin, and the command `python -m src.modules.auth.create_user` for the first admin.
- `src/modules/review`: correct a field, confirm a field, approve one exact version. Any change after an approval cancels it. The review keeps all approved values and their SHA-256.
- Proof (in `apps/api`): `uv run pytest -q` gives `594 passed in 103.93s (0:01:43)`. `uv run ruff check .`: `All checks passed!` It was 500 tests in 75 s before; the restart test alone takes about 14 s.
- R7: `tests/review/test_restart.py` starts the real api and worker, edits a field, kills both, starts them again, reads the same data and approves it.
- Web: sign-in, list, batch, upload and review pages use the new API. NextAuth, Keycloak and Supabase are gone from the code and the lockfile. `pnpm --filter web typecheck` and `pnpm --filter web build` pass.
- Tried once in a browser with the built web app, the real api, worker and PostgreSQL, the stub provider and the happy set: sign in, upload, a refused unclear number, approve, an edit that cancels the approval, sign out.
- **Not yet**: nothing is submitted. An approval queues a `submit` job that waits for Task 8. The analytics, audit and settings pages still show invented content (Tasks 9 and 10).
- **Not run**: Docker (`docker compose config -q` accepts the file), and a real https address.

## Task 8, submission: done

- `src/modules/declaration`: `payload.py` builds the declaration from the approved review only, `client.py` makes one HTTP call and says what the answer means, `service.py` does the steps. Jobs `submit` (through the graph) and `ask_result`.
- `GET /api/batches/{id}/submission` and `POST /api/batches/{id}/submission/retry`. The batch page shows the application number (AJU), the reason and "Try again".
- Proof (in `apps/api`): `uv run pytest -q` gives `716 passed in 120.26s (0:02:00)`, 122 of them in `tests/declaration`, against the real simulator app over HTTP. `uv run ruff check .`: `All checks passed!`
- R8: the simulator receives the approved B/L number, weight and value. R9: a worker that is killed at ten different places, two workers with the same job, a lost answer and two gateway timeouts all give one record in the simulator and one submission.
- An answer that is not clear gives the status `uncertain`. The data stays closed until a person tries again with the same number.
- R3: the private mode test now runs to the final status, with the simulator on this computer.
- R7: the restart test now also submits after the restart.
- Deleted: `services/ceisa_client.py`, `services/ceisa_auth.py`. `services/ceisa_svc.py` and `tasks/` went with Task 3.
- **Not shown**: the real CEISA system. The field names come from the old payload builder and the simulator, not from an official document.
- **Limit**: when customs answers 4xx without a reason after an attempt that may have arrived, the batch stays `uncertain` until customs gives a clear answer. There is no button to give up such a declaration.

## Task 9, audit log: done

- Migration `20261227_009_app_role.sql`: the role `tradeflow_app` for the api and the worker can only read and add history rows. A trigger refuses UPDATE, DELETE and TRUNCATE for the owner too. Local database, tests, `docker-compose.yml` and `.env.example` use this role.
- `python -m src.modules.audit.verify`: exit code 0 or 1, prints the first broken row, or the last id and hash.
- `GET /api/history` and `GET /api/batches/{id}/history`, own company only. The page `/audit` and the batch page show who, when, before and after. The invented blockchain page is gone.
- New in the history: wrong passwords and locked accounts, when the account exists.
- Proof (in `apps/api`): `uv run pytest -q` gives `762 passed in 129.15s (0:02:09)`; `uv run ruff check .`: `All checks passed!` `pnpm --filter web typecheck` and `build` pass. All database tests run as `tradeflow_app`.
- One test walks a batch from upload over a rejection to acceptance and compares the complete list of history rows.
- Tried on the local database: `src.migrate` applied all files, `verify` printed `In order: 0 rows`, exit code 0.
- Deleted: `contracts/`, `packages/blockchain`. `blockchain_svc.py` went with Task 3.
- **Limit**: `verify` cannot find that the newest rows were deleted. Note the last row somewhere else (docs/HUMAN.md).
- **Not shown**: `docker compose up` (Docker is off); the file was only parsed. The pages were type-checked and built, not opened in a browser.
- **Change for an existing `.env`**: `DATABASE_URL` needs the role `tradeflow_app`, and `OWNER_DATABASE_URL` is new.

## Task 11, evaluation: done, except the final test (open)

- `eval/score.py`: the rules of `finetune/score.py` for every provider, plus text similarity (ANLS, cut-off 0.5) for names, vessel and ports. `eval/run.py`: `saved`, `smoke` and `test`.
- Proof: `uv run --project apps/api python -m eval.run saved` on a clean copy of commit `2945713` gives base 567/660 and v2 642/660 on 60 `dev` documents, 60/66 and 61/66 on 6 `smoke` documents, the same as `finetune/HASIL-V2.md`. Saved in `eval/results/2026-12-25-2945713-saved.json`.
- What the checks do with these answers: all 18 `dev` and 5 `smoke` mistakes of v2 go to a person, and 22 of its 619 right `dev` values do so for nothing. For the base model 2 of 93 `dev` mistakes and 2 of 6 `smoke` mistakes pass. The `dev` pages have a clean text layer, so this says nothing about scans.
- Tests: 15 in `eval/tests`, now part of `uv run pytest -q` and CI.
- `uv run --no-project --python 3.13 --with pytest --with numpy --with pillow --with pdf2image --with reportlab pytest -q finetune/test_kit.py`: 20 passed, 1 failed. `test_data_is_repeatable` needs the system program poppler, which is not installed.
- **Open**: the final test. 5 of 20 labelled documents, **15 are missing** (docs/HUMAN.md). `eval.run test` stops with that message.
- **Not run**: Gemini, Ollama, a new training. **Not uploaded**: the model card is ready in `docs/model-card-olm-ocr-cipl-v2.md`.
- Deleted: `eval/run_eval.py`, `eval/test_ocr_accuracy.py`, notebooks nb0, nb1, nb3, nb4.

## Task 10, interface and end-to-end test: done

- Screens: sign-in, declarations, upload, declaration, review, history, add user (admin). Every field shows its value, page and reason beside a picture of the document. The approve bar lists what still blocks approval and jumps to it.
- New in the api: `GET /api/system` and `GET /api/batches/{id}/documents/{doc}/pages`, also with `/{number}` for the picture.
- `demo.py`: `uv run --project apps/api python demo.py` starts everything with a fictional company and prints the address and a new password. Ctrl+C stops what it started.
- Proof: `pnpm --filter web test:e2e` gives `7 passed (2.1m)` in Microsoft Edge: accepted, rejected and corrected, sign-in to approval with the keyboard only, refused values, a renamed file, an unknown document, a result that is not known. Each test fails on a console error; two refusal tests allow the 422 and 409 lines that the browser writes itself.
- Proof (in `apps/api`): `uv run pytest -q` gives `780 passed in 141.07s (0:02:21)`; `uv run ruff check .`: `All checks passed!`
- After a green run, a run with a failing test, and a demo whose simulator was killed, nothing was listening on the four ports.
- No screen scrolls sideways at 390 or 1440 px. Screenshots and the source of every number: `docs/evidence/`.
- The simulator now names the HS code that it refuses; before, it always wrote `00000000`.
- **Not shown**: a real model behind the screens (only recorded answers), a screen reader, Firefox and Safari. The "result not known" screen was tested by changing the answer of the api in the browser.

## Task 12, release: prepared, not released

- `README.md` in the order the owner asked for. Its numbers come from `eval/results/` and, for handwriting, from `finetune/HASIL-V2.md`; it says which is which.
- Demo with one command: `uv run --project apps/api python demo.py`. Run on 2026-12-25: ready after 50 s, one shipment sent through `http://127.0.0.1:3000` from upload to `accepted`, an old version refused with 409, exit code 0, nothing listening afterwards.
- No carrier PDF in the demo: `uv run pytest -q tests/test_demo.py` gives `2 passed`.
- `compose.prod.yaml` (https in front, everything else on 127.0.0.1) and `scripts/backup.sh`. `docker compose -f docker-compose.yml -f compose.prod.yaml config -q` accepts the files. **Not shown**: neither was ever started.
- R13: not shown on this computer (without Docker the five programs together use 399 MB, `docs/evidence/memory-without-docker.md`). Shown later in CI, see the next block.
- **Not done, needs the owner**: the video, the tag `v6.0.0`. Steps in `docs/HUMAN.md`.

## Added after the plan: picture quality and the online demo

Asked for by the owner on 25 December 2026, together with the push, the pull request and the merge.

- **Picture quality** (`apps/api/src/modules/intake/quality.py`): brightness, contrast, sharpness, size and even light are measured at upload, before any model reads. A page that cannot be read is refused with advice for a new photo; a doubtful one goes on with a warning. `uv run pytest -q tests/intake`. The limits were set on 15 sample pages that a program damaged step by step. **Not shown**: photos from a real phone.
- **Docker, by CI** (job `compose`): `docker-compose.yml` is built and started, and one set of documents goes from upload to `accepted`. All containers together use 443 MiB (`docs/evidence/docker-stats-ci.md`), so R13 passes. `compose.prod.yaml` was still never started.
- **Online demo** (`Dockerfile.vercel`, job `online-demo`): one container with the stub provider only. Each visitor gets an own empty company. The data goes when the container stops.
- The first version on Vercel failed: every page after the sign-in said that the server gave no answer, because the web server used the address of the old version. CI did not see it, because its check never opened a page. Now it does, with that old setting present.

## Final check, 25 December 2026

Everything below ran in a **fresh clone in a new folder**, of commit `3f29560` (the tests, lint, types and build of `046c827`, which differs only by one line in `scripts/local_db.py`).

| Check | Result |
|---|---|
| `uv sync --frozen --extra dev`, `pnpm install --frozen-lockfile` | pass |
| `uv run ruff check --config pyproject.toml . ../../eval ../../demo.py` | `All checks passed!` |
| API and evaluation tests, in three parts at the same time | 157 + 279 + 435 = **871 passed**, none skipped |
| web `lint`, `typecheck`, `build` | pass |
| `pnpm --filter web test:e2e`, with nothing downloaded before | **8 passed** (3.0m) |
| `python -m eval.run saved` | base 567/660, v2 642/660, base 60/66, v2 61/66: the same as saved |
| `demo.py` and one shipment through the web address | upload to `accepted`, exit code 0, nothing left running |
| both compose files, `config -q` | accepted; never started |
| `finetune/test_kit.py` | 20 passed, **1 failed**: `test_data_is_repeatable` needs the system program poppler |

This check found one real bug: on a computer that never fetched PostgreSQL, the browser tests waited forever. npm got the same input that `demo.py` was reading. Fixed in `3f29560`.

### R1 to R13

Test files are in `apps/api/tests`.

| ID | Result | Proof |
|---|---|---|
| R1 files checked by content | **pass** | `intake/test_upload.py`: a renamed file is refused with the reason, 20 MB limit, the form decides the type. Also in the browser test |
| R2 one provider interface | **pass** with stand-in servers | `extraction/test_providers.py`. **Not shown**: a real Ollama, Gemini or olmOCR server |
| R3 private mode | **pass** | `extraction/test_private_mode.py`: outside connections blocked and recorded, the flow ends in `accepted`. The model in it is a stand-in |
| R4 number formats | **pass** | `extraction/test_numbers.py` |
| R5 comparison and rules | **pass** | `validation/test_rules.py`; `e2e/rejected.spec.ts` |
| R6 no submission without approval | **pass** | `review/test_review.py`, `declaration/test_submission.py`, `test_attack.py`, `test_attack2.py` |
| R7 review survives a restart | **pass** | `review/test_restart.py` kills both processes |
| R8 the approved version is sent | **pass** | `declaration/test_submission.py::test_customs_receives_what_was_approved` |
| R9 a retry makes no second submission | **pass** | `declaration/test_submission.py::test_two_submit_calls_give_one_record`, and after lost answers |
| R10 append-only history | **pass** | `audit/test_protection.py`: one changed row gives exit code 1. Cut-off newest rows show only against a code noted elsewhere |
| R11 only the own company | **pass** | 404 in `review/test_review.py`, `intake/test_upload.py`, `audit/test_history.py` |
| R12 honest evaluation | **fail, open** | dev and smoke are scored and can be calculated again. The final test needs 20 labelled documents: 5 exist, **15 missing**. Gemini and Ollama were never scored |
| R13 three containers under 2 GB | **pass** in CI | All five containers together: 443 MiB (`docs/evidence/docker-stats-ci.md`) |

### "Done means"

| Condition | Result |
|---|---|
| All R1 to R13 pass | **fail**: 12 pass, R12 open |
| CI green on `main` | **not shown**: PR 3 at `d7b3060` has all four CI jobs green, including `online-demo`, but `main` is not merged and its CI is unproven. GitGuardian is red with five false positives, recorded in handover section 7.2 |
| Public demo with fictional data | **fail**: the Vercel preview leads to the login, so `/upload` is not verified yet. The local demo works |
| README shows only supported numbers | **pass**; the handwritten row rests on the training report only |
| Three-minute video | **fail**: the owner records it, steps in `HUMAN.md` |

So v6.0 is not "done", and there is no tag `v6.0.0`.
