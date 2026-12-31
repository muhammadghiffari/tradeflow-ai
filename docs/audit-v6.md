# TradeFlow v6 audit

Baseline `bb754a1` on main. The scope covers extraction, review, the simulator, evaluation and audit history. No production customs endpoint was tested.

## Wave 1

The original amount cleaner could turn .50 into 50 before parsing. The parser now sees the full text. Leading decimal ambiguity requires correction. CV015 compares package families, CV016 checks packing list net against gross weight, and CV017 compares the currency evidence on each amount with the invoice currency. Specific unit conflicts block approval. A generic package label against a specific unit generates a warning. Weight and currency conflicts block approval. The tolerances and format checks in the rules file are application policy.

A failed read stays open. Clearing an optional value reopens it. To confirm a null, the operator records either not applicable or an exception for an unverifiable value. Mandatory values still require a correction. The audit event carries the prior reason, decision, actor and batch version. A comparison with a missing operand can still show NOT_CHECKED. Compact review remains advisory.

The worker keeps exception types instead of exception messages. New audit entries omit upload names and mask party names, identifiers and monetary amounts. Historical rows are immutable. Files, raw fields, review snapshots, operator emails and submissions remain sensitive. Restrict tenant access, storage and backup access, and only use synthetic data in the public demo. External providers receive document content.

Golden fixtures are regression inputs. Audit event order coverage and database hash-chain verification answer different questions. Run `python -m src.modules.audit.verify` from the API environment. A valid chain alone cannot detect loss of its tail.

## Outstanding limits

Tariff format does not prove classification. Invoice rows, mixed units and subtotals need reconciliation before any real filing workflow. Simulator acceptance establishes only the local test scenario. The [DJBC portal](https://openapi.beacukai.go.id/portal/) is the reference for future contract verification.
