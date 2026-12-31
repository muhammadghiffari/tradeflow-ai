# TradeFlow v6 audit

This audit started at `bb754a1`; the current implementation described here includes merged PRs [#5](https://github.com/muhammadghiffari/tradeflow-ai/pull/5), [#6](https://github.com/muhammadghiffari/tradeflow-ai/pull/6) and [#7](https://github.com/muhammadghiffari/tradeflow-ai/pull/7). The scope covers extraction, review, the simulator, evaluation and audit history. No real customs endpoint was tested.

The golden corpus contains 36 synthetic pages; routing behavior has mocked tests, but those tests are not a live run over the corpus. The labels have not been independently verified. The new golden and routing evaluations have not been run live on a GPU; they are regression tools, not evidence of production accuracy.

## Wave 1

The original amount cleaner could turn .50 into 50 before parsing. The parser now sees the full text. Leading decimal ambiguity requires correction. CV015 compares package families, CV016 checks packing list net against gross weight, and CV017 compares the currency evidence on each amount with the invoice currency. Specific unit conflicts block approval. A generic package label against a specific unit generates a warning. Weight and currency conflicts block approval. The tolerances and format checks in the rules file are application policy.

A failed read stays open. Clearing an optional value reopens it. To confirm a null, the operator records either not applicable or an exception for an unverifiable value. Mandatory values still require a correction. The audit event carries the prior reason, decision, actor and batch version. A comparison with a missing operand can still show NOT_CHECKED. Full review remains the default. An eligible batch may use the opt-in compact view described under Wave 3; explicit approval is still required.

The worker keeps exception types instead of exception messages. New audit entries omit upload names and mask party names, identifiers and monetary amounts. Historical rows are immutable. Files, raw fields, review snapshots, operator emails and submissions remain sensitive. Restrict tenant access, storage and backup access, and only use synthetic data in the public demo. External providers receive document content.

Golden fixtures are regression inputs. Audit event order coverage and database hash-chain verification answer different questions. Run `python -m src.modules.audit.verify` from the API environment. A valid chain alone cannot detect loss of its tail or a fully rewritten chain; compare an independently protected checkpoint as described below.

## Outstanding limits

Tariff format does not prove classification. The opt-in row workflow supports a limited invoice format and needs validation with real layouts. Simulator acceptance establishes only the local test scenario. The [DJBC portal](https://openapi.beacukai.go.id/portal/) is the reference for future contract verification.

## Wave 2

Apply the database migrations before starting the API and worker. Keep their settings identical.

- Set `EXTRACT_LINE_ITEMS=true` for invoices with a detailed FOB breakdown and packing lists with SKUs. This extends the Gemini and Ollama prompt and schema. olmOCR retains its trained header prompt and requires manual entry of missing rows. Review the original row page numbers, correct the rows, then approve the new snapshot. CV018 requires exact quantity and unit totals by SKU, matching HS codes, invoice currency, quantity times price and an exact sum to FOB. There is no implicit conversion, rounding allowance, discount or tax allocation. Incompatible documents need escalation outside this workflow. Header mode remains the default for the recorded demo.
- Mount a read-only JSON file for both services and set `BTKI_PATH` to its path. CV019 uses the calendar date in Jakarta at validation time. Supply the entire list for each edition with inclusive dates. A missing or overlapping current edition blocks approval when configured. Without a file the application checks the format only. Obtain an approved edition and verify it against [JDIH](https://jdih.kemenkeu.go.id/dok/pmk-50-tahun-2026). The example below is artificial and unsuitable for real declarations.
- Each OCR log entry contains page kind, model, elapsed seconds, attempts, result and available token counts. Missing usage stays unknown. For a service outage, check the preceding pages and all unread pages. A partial document requires human review. The worker renews active job leases. External calls still require idempotency.
- The Compose simulator uses a private named volume. A standalone single-process simulator can use `SIMULATOR_STATE_PATH` on a private writable volume. It retains payloads, so use synthetic data only. Reusing an AJU with different data returns HTTP 409. The status and scenario endpoints remain simulations.
- Run `python -m src.modules.audit.verify --export /path/new.json` in the API environment. Store the exported head outside database administrator control. Later run `python -m src.modules.audit.verify --compare /path/trusted.json --export /path/next.json`. An existing export is never overwritten. Truncation after the latest trusted head can still go undetected.

```json
[{"version":"synthetic","start":"2026-01-01","end":"2026-12-31","codes":["12345678"]}]
```

## Wave 3

Run `uv run --project apps/api python -m eval.run routing` only on an authorized olmOCR endpoint with distinct `OLMOCR_MODEL` and `OLMOCR_TYPED_MODEL` values. This makes live calls for three policies over the synthetic golden corpus. Compare the base model on all pages, the adapter on all pages and the configured policy that selects the adapter on text pages. Reported model identifiers come from the requests. Confirm the served revisions separately.

Check the failure lists and matched IDs before reading the category metrics. Only batches completed under all policies contribute to the comparison. Missing categories have no comparable results. Document P95 includes rendering, inference and checks. Set both USD token rates in the environment only when the same rates apply to both models. A null estimate indicates missing telemetry or prices. Token estimates exclude infrastructure and human review. Never infer image performance from saved typed answers. These small regression groups cannot certify a production threshold.

The review screen starts in full mode. For an untouched digital batch, the server can offer a compact view of every value with a link to the source page. Switching views does not confirm fields or submit anything. Open full review to edit. Pending changes, item rows, manual confirmations, inconsistent metadata and validation findings keep full review in place. The same version check and explicit approval apply in both views.
