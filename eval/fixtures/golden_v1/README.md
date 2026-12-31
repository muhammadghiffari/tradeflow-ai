# Golden v1 draft

These 30 synthetic PDFs cover ten three-document batches. Batches 001–002 are clean, 003–004 have light noise, 005–006 have stamps, 007–008 have additional pages, and 009–010 contain package-family and net-weight anomalies.

The labels and documents were authored together and are **not independently verified**. An independent reviewer must check every value against each PDF, including expected validation findings, before using these labels for scoring. Batch 010 also contains a EUR freight amount on a USD invoice (CV017). Do not use this corpus to report model quality until those gaps are closed.

Run `python -m eval.run golden` with a configured non-stub provider. Optional audit events can be supplied with `python -m eval.run golden --events events.json`; the JSON is a list of objects with `required` and `actual` arrays of event names for each scenario. ATC counts the longest ordered match over the total required events. With no file, ATC is null. This command uses the existing result commit metadata collection.

CFEM is the share of critical fields correct; NER is the share of numeric fields wrong. Silent error rate counts wrong, unflagged fields among all unflagged fields. FRR counts blocked batches among labelled valid batches. Validation precision and recall compare rule IDs per batch. P95 uses the nearest-rank batch extraction time. Empty denominators yield null.

With item mode enabled, batches 007 and 008 include item labels on invoices and packing lists. The reported row F1 is the mean across annotated documents. Each exact row matches at most once, including repeated SKUs. These labels cover only the item task on those documents. The other batches lack item labels. Use header mode for the original batch regression baseline.
