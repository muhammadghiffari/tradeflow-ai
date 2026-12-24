# Decisions

One line each. Newest at the bottom. "Owner" means the owner's written instruction for the v6 session.

- D01 Work stays local: no push, no pull request, no pushed tag, no history rewrite. The tag `v5.2-hackathon` is local (Owner). Where the plan says "in the pull request", the text goes in `docs/PROGRESS.md`.
- D02 Tests use a real PostgreSQL 17 from the npm package `@embedded-postgres/<platform>`, kept in `.local-db/` (git-ignored). LaporIn does the same with this package family. CI uses a PostgreSQL service instead, through `TEST_DATABASE_URL`.
- D03 SQLAlchemy runs synchronously on psycopg 3. The LangGraph PostgreSQL checkpointer needs psycopg 3 as well, and its async mode does not work on the default Windows event loop.
- D04 Providers answer with the field names in `finetune/schema.py` (`KEYS`), one set per document. `CEISAFields` is the declaration-level schema, built from those fields by plain code.
- D05 The audit writer `audit.service.record()` is made in Task 3, because Tasks 4 to 8 must write audit rows in their own transactions. Task 9 adds the check command, the database permissions and the page.
- D06 The `current_user` dependency exists from Task 4 and answers 401 until Task 7 adds sign-in. There is no "disable auth" switch.
- D07 A field that needs a person has status `needs_check` and a reason. Approval is refused until a person confirms or edits each such field.
- D08 A model value that is not found in the PDF text layer goes to a person (`not_in_text`). A value read from an image page always goes to a person (`read_from_image`).
- D09 Private mode is enforced while the app runs, not only in a test: settings refuse a remote Ollama address or an Ollama cloud model, and a Python audit hook refuses connections to hosts that are not configured local services.
- D10 `olmocr` uses the v2 model only for pages with a text layer (typed). Scans and photos use the base model, and every value goes to a person.
- D11 The `stub` provider returns recorded answers for known fictional files, found by SHA-256. For any other file it returns empty fields with a reason. It never guesses.
- D12 The database holds the approval. The LangGraph checkpoint only holds the place in the flow, so a resumed graph reads the approved review again from the database before it submits.
- D13 The application number (AJU) is made once per approved review and sent with every attempt. The simulator returns the existing record for a known number, so a crash between sending and saving cannot create a second submission.
- D14 CI runs `pytest --ignore=tests/integration`: those old tests need Keycloak, MinIO and other live services that v6 removes. It stays red on the old failing tests and old ruff errors rather than hiding them.
- D15 `parse_number`: one separator before exactly three digits (`1.234`, `21.585`) is read as thousands and flagged `ambiguous`. Malformed (`13.600.00`), percent or several numbers give value `null` with `ambiguous`, so a person checks. A minus sign gives `null`. Old pipeline: flagged fields raise the `AMBIGUOUS_NUMBER` warning, which sends the batch to review.
- D16 The session that claimed a job is the one that may finish or fail it: `claim` notes worker and attempt number in `session.info`, and `finish`/`fail` compare them with the row. This keeps the planned signatures, and a worker that lost its lease is always refused (`LeaseLost`).
- D17 A job handler runs as `handler(session, job)`, and its changes and "done" are one transaction. An expired lease that nobody took may still be finished, or a job slower than its lease would never end.
- D18 A database dependency in a route is always `DbSession` from `src/db.py`: it commits before the answer is sent. FastAPI's default commits after it, so a failed commit would look like a success.
- D19 `migrate` waits for its lock by polling. A blocking advisory lock deadlocks with `CREATE INDEX CONCURRENTLY` in the LangGraph checkpointer setup (seen in a test).
- D20 Settings hold only what running code uses: `DATABASE_URL` and `VALIDATION_RULES_PATH`. Each later task adds its own. Sessions are random tokens stored as hashes, so there is no `SECRET_KEY`.
- D21 The old integration tests are deleted with the services they needed. CI runs all tests again, which ends D14.
- D22 The API reads the upload form itself, after the sign-in check, and counts the bytes: an `UploadFile` parameter would store a body of any size before the first line of our code runs. Limits: 20 MB a file, 61 MB a request, 30 pages, 40 megapixels a picture (also for pictures inside a PDF).
- D23 A file must start with the PDF, PNG or JPG signature at byte 0 and open completely. PDFs with other bytes before the header are refused, because such a file can be two formats at once.
- D24 `STORAGE_DIR` (default `storage/`, git-ignored) must be the same folder for the API and the worker. Compose mounts one volume in both.
- D25 The web app sends `/api/*` to the API as a `fallback` rewrite, so its own NextAuth routes keep working until Task 7. `proxyClientMaxBodySize` is 61 MB: with the Next default of 10 MB a larger upload hung for 30 s and failed (seen in a real run).
- D26 A checked value has one fixed form (amount `12500.75`, packages `480 CTNS`, date `2026-06-12`, container `MRKU1234567`) or is null. The model's own answer stays in `fields.raw`, a cut-off seal number in `fields.note`.
- D27 The ISO 6346 check digit of a container number is not used: all five numbers in the two fictional sets have a wrong one, so it would send every demo batch to review for no reason.
- D28 An ID, voyage number or port on a typed page passes only when its own label is printed beside or above it. Another label gives `other_number`, no known label gives `label_not_found`. On the dev set this costs no right v2 answer and catches the "Booking No." mistakes.
- D29 A date such as 08/01/2022 goes to a person (`ambiguous_date`), because it can be January or August. Incoterms must start with a known code.
- D30 Models are asked page by page. Each value then has a page and a long file fits a small context. Two pages with different values give `pages_disagree`.
- D31 In private mode the only accepted addresses are this computer and the Docker names `db`, `ollama`, `simulator` and `host.docker.internal`. Another computer in the same network counts as outside. The database address is checked too, because the guard cannot see its driver.
- D32 Before a document is sent, the Ollama provider asks `/api/show` and stops when the model has a `remote_host` or `remote_model`: a cloud model can have any local name.
- D33 On Windows, asyncio connects without a Python audit event, and `socket.connect` with a name asks DNS before the event. The private mode guard therefore also wraps those functions.
- D34 A provider failure (timeout, HTTP error, bad JSON) is a reason in the fields, and the job is not tried again. A crash in our own code is tried again, and after five times the batch goes to review with `extraction_failed`.
- D35 Default local model: `granite4:3b` (2.1 GB on ollama.com, Apache 2.0). Its page does not list Indonesian. It has not been tried here.
