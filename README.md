# TradeFlow

TradeFlow reads a shipment's bill of lading, packing list and commercial invoice, checks their values against deterministic rules, and lets an operator review and approve a customs declaration. An approved declaration is sent to a **CEISA 4.0 simulator**. The project has never connected to the real customs system.

[Try the public demo](https://ai-tradeflow.vercel.app) with fictional documents only. It uses recorded answers, not a live model; its data is temporary.

## How it works

```mermaid
flowchart LR
    A[Upload three documents] --> B[Extract fields]
    B --> C[Check values and cross-document rules]
    C --> D[Human review and versioned approval]
    D --> E[Build payload from approved data]
    E --> F[CEISA simulator]
    F --> G[Show status or return to review]
    D -.-> H[Append-only audit history]
    E -.-> H
```

The FastAPI modular monolith runs as an API and a worker. PostgreSQL stores application data, the job queue, LangGraph `PostgresSaver` checkpoints and an append-only SHA-256 hash-chained audit log. The Next.js interface and HTTP simulator are separate processes; simulator persistence is optional for standalone use and configured with a volume in Compose. The model proposes values; code checks them, and a signed-in person must approve the exact version sent. An edit cancels the approval.

## Quick start

Install Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22 and pnpm. The first start needs internet access to download dependencies; no Docker or API key is required.

```bash
uv run --project apps/api python demo.py
```

The command starts a local demo with fictional data and recorded answers, then prints the address and sign-in. Try the PDFs in `eval/integration_fixtures/CIPL_HappyPath_CDP_01` or `CIPL_Rejected_CDP_01`. Press Ctrl+C to stop it. The demo is not a live-model evaluation.

## Capabilities

| Feature | Behavior and evidence |
|---|---|
| Extraction and checks | Configurable providers propose fields; code checks formats, evidence and cross-document consistency. Leading decimals such as `.50` and `.75 KG` are flagged for correction rather than silently changed. See [extraction tests](apps/api/tests/extraction/). |
| Package, weight and currency checks | CV015–CV017 check package families, net versus gross weight, and amount currency evidence against the invoice currency. Rules live in [validation_rules.json](packages/db/validation_rules.json). |
| Item reconciliation | `EXTRACT_LINE_ITEMS=true` enables the limited opt-in invoice and packing-list row workflow and CV018. It supports FOB itemized invoices and packing lists with SKUs; olmOCR keeps its header prompt and missing rows require manual entry. |
| Versioned tariff reference | `BTKI_PATH` enables CV019 against a locally supplied, dated BTKI JSON reference. Without it, HS validation is format-only; no official tariff catalogue ships here. |
| Audit and checkpoint | New history entries mask selected sensitive values. A separately stored checkpoint can detect removal or alteration of history through that checkpoint; it cannot protect rows added later. See [audit operations](docs/audit-v6.md). |
| Compact review | Eligible digital batches offer an opt-in compact view. Full review is the default; either view requires explicit approval of the same version. |
| Model routing | With `OLMOCR_TYPED_MODEL` set, the optional `olm-ocr-cipl-v2` adapter reads text pages while the base olmOCR model reads image pages. The setting is empty by default. Mocked routing tests cover selection and failure handling; the golden corpus has 36 synthetic pages. No live routing improvement is assumed. |

These features have automated coverage in the repository; see the [audit notes](docs/audit-v6.md) for test scope and operating limits.

## Configuration

Settings come from `.env` and `apps/api/src/config.py`. For a normal API and worker deployment, configure the database and simulator as shown in [`.env.example`](.env.example), apply migrations, and use the same settings for both processes.

| Setting | Purpose |
|---|---|
| `EXTRACTION_PROVIDER` | `stub` (recorded demo answers), `gemini`, `ollama` or `olmocr`. Real providers need their own configuration and may send document content to the provider. |
| `OLMOCR_BASE_URL`, `OLMOCR_MODEL`, `OLMOCR_TYPED_MODEL` | Configure an authorized olmOCR endpoint, base model and optional typed-page adapter. An empty adapter setting uses the base model for all pages. |
| `EXTRACT_LINE_ITEMS=true` | Enable item extraction and reconciliation; the default is header-only. |
| `BTKI_PATH` | Path to an operator-supplied, versioned tariff reference; leave empty for format-only HS checks. |

`compact_review` is configured in [`validation_rules.json`](packages/db/validation_rules.json); the operator chooses the compact view only when the batch is eligible. See [audit notes](docs/audit-v6.md) for eligibility and an example BTKI file.

## Tests and evaluation

```bash
cd apps/api
uv sync --extra dev
uv run pytest -q
uv run ruff check --config pyproject.toml . ../../eval
```

The API suite uses PostgreSQL; see [developer commands](AGENTS.md) for Docker or the local database helper. From the repository root, with a configured **non-stub** provider:

```bash
uv run --project apps/api python -m eval.run golden
uv run --project apps/api python -m eval.run routing  # requires distinct olmOCR base and adapter models
```

Both commands make live provider calls. The routing run compares base-only, adapter-on-all-pages and current routing on the same successfully completed batches. Check failures and matched IDs before interpreting results. Page telemetry records requested model identifiers, which do not independently prove which server revision was served. Optional token prices estimate provider charges only when usage is available. See [golden corpus notes](docs/audit-v6.md) and the [model card](docs/model-card-olm-ocr-cipl-v2.md).

## Limits

- CEISA behavior and payloads are simulator contracts, not verified real-system integration.
- Golden documents are synthetic and their labels have not been independently verified. They are regression inputs, not evidence of production accuracy. Live GPU evaluation of the new golden and routing comparisons has not been run.
- Item reconciliation covers a restricted document format. An HS reference checks a supplied code against a dated list; it does not classify goods.
- Audit chain verification needs an independently protected checkpoint to detect loss through that checkpoint. Files, reviews, submissions and older audit entries can still contain sensitive data.
- Photo-quality thresholds come from artificially degraded samples, not a study of real phone photos. Production Compose and recovery procedures have not been proven in deployment.
- Duplicate document uploads are not deduplicated. The interface does not provide password changes or account blocking.
- Ollama private mode restricts API and worker connections; its tests use a stand-in, and the guard cannot inspect what the separate Ollama process does. See [owner tasks](docs/HUMAN.md).

See [audit notes](docs/audit-v6.md), [decisions](docs/DECISIONS.md), [progress](docs/PROGRESS.md) and [owner tasks](docs/HUMAN.md). Documents ending in `v5.2` are historical background; their targets are not measured results.
