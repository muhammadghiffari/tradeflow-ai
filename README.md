# TradeFlow

TradeFlow reads the three papers of an import shipment, lets a person check every doubtful value, and sends the approved declaration to a **simulator** of the Indonesian customs system (CEISA 4.0). It has never been connected to the real one.

**Try it:** [ai-tradeflow.vercel.app](https://ai-tradeflow.vercel.app). Fictional documents, recorded answers instead of a model, and data that disappears when nobody uses it for a while.

## The problem

A customs clerk types the same shipment from three documents into one declaration: the bill of lading, the packing list and the commercial invoice. The papers come from different companies and often disagree. One wrong container number or package count can stop the declaration. A language model reads such papers quickly, but it sometimes gives a wrong value with full confidence, and the papers are confidential.

So here the model only proposes. Plain code checks each value, a person decides, and in private mode nothing leaves the computer.

## The flow

```mermaid
flowchart LR
    A[Three documents] --> Q{Can the scan or<br>photo be read?}
    Q -->|no: advice for<br>a new photo| A
    Q -->|yes, or doubtful<br>with a warning| B[Model reads fields]
    B --> C{Plain code<br>checks each value}
    C -->|clear| D[Compare the<br>three documents]
    C -->|doubtful, or read<br>from a picture| P
    D --> P[A person corrects,<br>confirms and approves]
    P -->|exactly the approved version| S[CEISA simulator]
    S -->|rejected with a reason| P
    S -->|accepted| E[Done]
```

TradeFlow records workflow events in a PostgreSQL-backed append-only audit log with SHA-256 hash chaining. It records the actor, time and state changes. New events mask importer and exporter identities and monetary values. One FastAPI program runs as `api` and `worker`, PostgreSQL holds the data, the jobs, the LangGraph state and the history, and Next.js is the interface.

### Who decides what

The flow is a fixed [LangGraph](apps/api/src/modules/extraction/graph.py) with three steps: `extract`, `check`, then a stop for the person, then `submit`. The model never chooses the next step.

| Page | Goes to |
|---|---|
| PDF with real text | the model for typed pages; plain code compares each value with the printed text |
| Good scan or photo | the base model; every value still goes to a person |
| Doubtful picture: under 1000 pixels, dark, soft, faint, or a strong shadow | the same, with a warning beside the page |
| Useless picture: under 600 pixels, very dark, or very blurred | nobody: the upload is refused and says how to take a better one |

The limits are in [`quality.py`](apps/api/src/modules/intake/quality.py). They come from sample pages that were made worse step by step, not from real phone photos. Glare, folds and a cut-off edge are not measured.

## What a person must approve

- **Every declaration.** Nothing is sent before a signed-in person approves that exact version. Any change after the approval cancels it. What is sent is built from the approved data only, and its SHA-256 must still match.
- **Every value read from a scan, a photo or handwriting**, even when the model sounds sure.
- **Every value with a doubt.** Some examples: a container number that is not 4 letters and 7 digits, a package total in `SET` or `PCS`, a number like `1.234`, a date like `03/04/2026`, a value that is not printed on the page.
- **Every conflict** between the three documents. A difference in package count, another importer or a wrong sum blocks approval until it is corrected.

## Private mode

With `EXTRACTION_PROVIDER=ollama` the documents are read by a model on this computer.

- The program refuses to start when the database, Ollama or the simulator is at an outside address, and it refuses an Ollama model that runs in Ollama's cloud.
- Inside the `api` and `worker` programs, a guard stops every connection and every name lookup to another computer, also from libraries and background threads.
- **Proof:** [`test_private_mode.py`](apps/api/tests/extraction/test_private_mode.py) sends documents from upload to the final status with this guard on and records every address. Only this computer was contacted. The same file gives the worker a part that tries to leak, and shows that it is stopped.
- **What the proof does not cover:** the test uses a small stand-in for Ollama, because Ollama is not installed on the development computer. No real local model has read a document in this project yet. The guard cannot see what the Ollama program itself does. The steps for a real run are in [`docs/HUMAN.md`](docs/HUMAN.md).

## Evaluation

The [model card](docs/model-card-olm-ocr-cipl-v2.md) describes the optional typed-page adapter. The [historical replay](eval/results/2026-12-25-2945713-saved.json) used development documents that informed checkpoint selection. It cannot establish current production accuracy.

Run `uv run --project apps/api python -m eval.run golden` with a real configured provider for synthetic regression testing. The corpus README describes the optional audit event input. [Audit notes](docs/audit-v6.md) describe the review policy and limitations.

## Limits

- CEISA is a simulator. The payload reflects the local simulator contract.
- Default header extraction sends a list of tariff codes and can collapse repeated codes. Enable `EXTRACT_LINE_ITEMS=true` for item review and reconciliation on FOB itemized invoices with packing-list SKUs. See [operating limits](docs/audit-v6.md).
- The independent final benchmark is incomplete. The public demo replays recorded answers.
- HS and port checks cover format. Set `BTKI_PATH` to enable an additional dated HS reference check. No official tariff catalogue ships with this repository.
- CI starts `docker-compose.yml` and sends one set of documents through it. `compose.prod.yaml` was never started.
- The public demo is one container that Vercel stops when nobody uses it, so it is not a place for real work.
- The history shows that a row was changed or removed, but not that the newest rows were cut off, unless the last code was noted elsewhere.
- The same papers uploaded twice make two declarations; the program does not notice.
- A user cannot change a password, and an account cannot be blocked in the interface.

## Try it on this computer

You need Python 3.13 with [uv](https://docs.astral.sh/uv/), Node.js 22 with pnpm, and internet for the first start. No Docker and no API key.

```bash
uv run --project apps/api python demo.py
```

It starts everything with fictional data and recorded answers (no model), and prints the address and the sign-in. Upload the three PDFs from `eval/integration_fixtures/CIPL_HappyPath_CDP_01`, then the ones from `CIPL_Rejected_CDP_01`, which contain four mistakes on purpose. Ctrl+C stops it.

## Develop

```bash
cd apps/api && uv sync --extra dev
uv run pytest -q
uv run ruff check --config pyproject.toml . ../../eval
```

| Where | What |
|---|---|
| [`docs/PRD-v6.md`](docs/PRD-v6.md) | what is built, and what was cut |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | each task with the command that proves it |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | why it is built this way |
| `apps/api/src/modules` | intake, extraction, validation, review, declaration, audit, auth |

The files that end in `v5.2` describe the hackathon version. Their numbers were targets, not measurements.
