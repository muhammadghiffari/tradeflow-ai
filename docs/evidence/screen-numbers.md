# Every number on the screens and where it comes from

The screenshots in this folder show the demo: a fictional company, the sample files in `eval/integration_fixtures`, and recorded answers (`stub`) instead of a model. They say nothing about how well a model reads. `SCREENSHOTS=1 pnpm --filter web test:e2e` makes them again.

There are no totals, percentages, scores or time savings on any screen. Every request is limited to the company of the signed-in person.

| Screen | Number | Source |
|---|---|---|
| all | declaration name, for example `36207937` | first 8 characters of `batches.id` |
| Declarations | rows | `GET /api/batches`: `batches` of the company, newest first, at most 100 |
| Declarations | Uploaded, Last change | `batches.created_at`, `batches.updated_at`, in Jakarta time |
| Declaration, Review | version | `batches.version`; every saved change adds 1 |
| Declaration | application number (AJU), reference | newest row of `submissions` for the batch: `aju`, `reference` |
| Declaration, Review | approved version, time, SHA-256 | newest row of `reviews` for the batch: `version`, `approved_at`, `data_sha256` |
| Review | values and their page | `fields.value`, `fields.page` (`GET /api/batches/{id}/fields`) |
| Review | "4 points still block approval" | counted in the browser from two answers: rules with severity `ERROR` in `GET /api/batches/{id}/validation`, and `fields` with status `needs_check`. A change that is typed but not saved counts too. The API checks again when someone approves. |
| Review | numbers inside a reason, for example "within 0.5%" | the `message` of the API; the limits are in `packages/db/validation_rules.json` |
| Review | "Page 1 of 1" and the yellow marks | `GET /api/batches/{id}/documents/{doc}/pages`: read from the stored file when the page is opened. Text pages only; a scan has no marks. |
| History | who, when, before, after | `GET /api/history` and `GET /api/batches/{id}/history`: rows of `audit_log`, newest first |
| Upload | 20 MB | fixed text; the limit is `MAX_FILE` in `modules/intake/routes.py` |
| Add user | 12 to 200 characters | fixed text; the limits are in `modules/auth/service.py` |
