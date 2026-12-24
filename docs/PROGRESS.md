# Progress v6

Branch `v6/end-to-end`, local only. One block per task: status, the command that proves it, the result.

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
