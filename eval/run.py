"""Evaluation. Run in the root of the repository:

uv run --project apps/api python -m eval.run saved   scores the saved answers of finetune/results; calls no model
uv run --project apps/api python -m eval.run smoke   asks the model of .env about the 6 typed fictional documents
uv run --project apps/api python -m eval.run test    the final test, once for each model, from 20 labelled documents on
uv run --project apps/api python -m eval.run routing compares three live olmOCR strategies on the golden batches

The result goes to eval/results/<date>-<commit>-<group>.json, with the raw answers. Labels are only read, never written.
"""

import ast
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://nobody@127.0.0.1:9/none")  # required, never used here

from eval.score import KEYS, golden_match, golden_metrics, judge, line_item_f1, report, routing_cost, rules

from src import private_mode
from src.config import REPO, settings
from src.modules.extraction import pages as pages_module
from src.modules.extraction.checks import check_document, check_extraction
from src.modules.extraction.pages import read_pages
from src.modules.extraction.providers import Olmocr, provider_for
from src.modules.extraction.service import storable
from tests.extraction.dev_set import dev_documents, saved_answers

GROUND_TRUTH = REPO / "eval/ground_truth/v6.json"  # [{file, doc_type, answer}], typed by the owner
HANDWRITTEN = REPO / "finetune/handwritten"
RESULTS = REPO / "eval/results"
ENOUGH = 20
GOLDEN = REPO / "eval/fixtures/golden_v1/labels.json"


def golden_set() -> list[dict]:
    """Read the synthetic batch manifest without touching the owner's ground truth."""
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def smoke_set() -> list[dict]:
    """The labels typed in finetune/make_smoke.py. Only its plain values are run, not the part that draws pictures."""
    tree = ast.parse((REPO / "finetune/make_smoke.py").read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if isinstance(node, ast.Assign) and not isinstance(node.value, ast.Call)]
    values: dict = {}
    exec(compile(tree, "make_smoke.py", "exec"), values)  # noqa: S102  our own file
    return [{"image": f"smoke/{i}.jpg", "file": f"eval/integration_fixtures/{file}", "doc_type": doc_type,
             "answer": dict(zip(KEYS[doc_type], answer, strict=True))}
            for i, (file, doc_type, answer) in enumerate(values["ROWS"])]


def test_set() -> list[dict]:
    lines = (HANDWRITTEN / "labels.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [row | {"file": f"finetune/handwritten/{Path(row['image']).stem}-000.jpg"} for row in map(json.loads, lines)]
    if GROUND_TRUTH.exists():
        rows += [row | {"image": row["file"]} for row in json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))]
    for row in rows:
        if wrong := set(KEYS[row["doc_type"]]) ^ set(row["answer"]):
            sys.exit(f"{row['file']}: these fields are missing or not known: {', '.join(sorted(wrong))}")
        if not (REPO / row["file"]).is_file():
            sys.exit(f"{row['file']}: no such file")
    return rows


def require_enough(rows: list[dict]) -> None:
    if (have := len({row["file"] for row in rows})) < ENOUGH:
        sys.exit(f"The final test stays closed: {have} of {ENOUGH} labelled documents, {ENOUGH - have} are missing. "
                 "Steps for the owner: docs/HUMAN.md")
    if _git("status", "--porcelain", "--", str(GROUND_TRUTH.parent), str(HANDWRITTEN)):
        sys.exit("Commit the labels first: git then shows that they are older than the answers of the model.")


def require_first_time(provider: str, model: str) -> None:
    for path in RESULTS.glob("*.json"):
        old = json.loads(path.read_text(encoding="utf-8"))
        if (old.get("group"), old.get("provider"), old.get("model")) == ("test", provider, model):
            sys.exit(f"The final test runs once for each model, and this one has its result: {path.name}")


def model_name() -> str:
    match settings.EXTRACTION_PROVIDER:
        case "stub":
            sys.exit("The stub provider has recorded answers, so a score would compare data with itself. Set another one.")
        case "gemini":
            return settings.GEMINI_MODEL
        case "ollama":
            return settings.OLLAMA_MODEL
    return f"{settings.OLMOCR_MODEL}, typed pages: {settings.OLMOCR_TYPED_MODEL or settings.OLMOCR_MODEL}"


def saved() -> dict:
    """The answers of the training notebook against the same labels, and what the checks of the app do with them."""
    groups, checks = {"dev": dev_documents(), "smoke": smoke_set()}, {}
    scores = {}
    for group, rows in groups.items():
        pages = [_pages(row) for row in rows]
        for model in ("base", "v2"):
            answers = {image: rules.parse(raw) for image, raw in saved_answers(f"{model}-{group}").items()}
            scores[f"{model}-{group}"] = report(rows, answers)
            count: Counter = Counter()
            for row, page in zip(rows, pages, strict=True):
                answer = answers[row["image"]] or {}
                count += _effect(judge(row, answers[row["image"]]), answer, check_document(row["doc_type"], answer, page))
            checks[f"{model}-{group}"] = dict(count)
    return {
        "group": "saved", "model": "allenai/olmOCR-2-7B-1025 (base) and olm-ocr-cipl-v2, answers from finetune/results",
        "notes": [
            "The labels of dev are built again by finetune/make_data.py with its seed; smoke is typed in make_smoke.py.",
            "dev: 24 of the 60 documents were also used to choose the checkpoint of v2.",
            "checks: the dev pages are drawn again with a clean text layer, so scan damage plays no part. "
            "The label words in checks.py were written with these layouts in view. Other layouts will give more flags.",
            "Not here: the handwritten test (base 44/55, v2 43/55). Its raw answers are not in the repository; "
            "the numbers stand only in finetune/HASIL-V2.md.",
        ],
        "scores": scores, "checks": checks,
    }


def _pages(row: dict) -> list:
    with patch.object(pages_module, "_jpeg", return_value=b""):  # no model looks at the pictures
        if "file" in row:
            return read_pages(REPO / row["file"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dev.pdf"
            path.write_bytes(row["pdf"])
            return read_pages(path)


def _effect(verdicts: dict, answer: dict, checked: dict) -> Counter:
    """How many wrong answers reach a person, and how many right ones do so for nothing."""
    def name(key: str) -> str:
        if verdicts[key] != "right":
            return "mistake_flagged" if checked[key].reason else "mistake_passed"
        if answer.get(key) in (None, "", []):
            return "right_and_empty"
        return "right_flagged" if checked[key].reason else "right_passed"
    return Counter(map(name, verdicts))


async def _ask(rows: list[dict], strategy: str | None = None) -> list[dict]:
    answers = []
    for row in rows:
        path = REPO / row["file"]
        started = time.perf_counter()
        pages, sha256 = read_pages(path), hashlib.sha256(path.read_bytes()).hexdigest()
        provider = RoutingProvider(row["doc_type"], strategy) if strategy else provider_for(row["doc_type"], sha256)
        result = await provider.extract(pages)
        fields = result.fields
        checked = check_extraction(row["doc_type"], fields, pages)
        answers.append({
            "file": row["file"], "sha256": sha256, "doc_type": row["doc_type"], "pages": [page.kind for page in pages],
            "seconds": round(time.perf_counter() - started, 4), "page_metrics": result.metrics,
            "answer": {key: storable(field.value) for key, field in fields.items()},
            "provider_reasons": {key: field.reason for key, field in fields.items() if field.reason},
            "flagged": {key: field.reason for key, field in checked.items() if field.reason},
            "checked": {key: {"value": storable(field.value), "reason": field.reason,
                              "source": field.source, "page": field.page, "note": field.note,
                              "status": field.status} for key, field in checked.items()},
        })
        print(f"{row['file']}: {answers[-1]['seconds']} s", flush=True)
    return answers


def _evaluate(rows, answers):
    from src.modules.validation.rules import BatchData, DocumentEvidence, FieldEvidence, FieldRef
    from src.modules.validation.service import readiness, validate

    values, evidence, documents, open_fields = {}, {}, {}, []
    fields = []
    for row, answer in zip(rows, answers, strict=True):
        documents[row["doc_type"]] = DocumentEvidence("application/pdf", page_kinds=tuple(answer["pages"]))
        for key in KEYS[row["doc_type"]]:
            ref = FieldRef(row["doc_type"], key)
            field = answer["checked"][key]
            values[ref] = field["value"]
            evidence[ref] = FieldEvidence(field["source"], field["page"], field["reason"], field["note"], field["status"])
            if field["reason"]:
                open_fields.append(ref)
            correct = golden_match(key, row["answer"][key], field["value"])
            fields.append({"key": key, "correct": correct, "flagged": bool(field["reason"])})
        if "line_items" in answer["checked"]:
            ref = FieldRef(row["doc_type"], "line_items")
            items = answer["checked"]["line_items"]
            values[ref] = items["value"]
            if items["reason"]:
                open_fields.append(ref)
            if "line_items" in row:
                answer["line_item_f1"] = line_item_f1(row["line_items"], items["value"] or [])
    data = BatchData(values, open_fields, documents, evidence)
    findings = validate(data)
    ready = readiness(findings, data)
    return fields, ready


def golden(events: list[dict] | None = None) -> dict:
    from src.modules.validation.rules import Severity

    model = model_name()
    if settings.private:
        private_mode.install(settings.service_hosts)
    batches = golden_set()
    fields, validation, compact, durations, results, batch_results = [], [], [], [], [], []
    for batch in batches:
        rows = batch["documents"]
        answers = asyncio.run(_ask(rows))
        judged, ready = _evaluate(rows, answers)
        fields.extend(judged)
        has_error = any(not field["correct"] for field in judged)
        findings = ready.findings
        actual = {f.rule_id for f in findings if f.severity != Severity.NOT_CHECKED}
        expected = set(batch["expected_findings"])
        validation.append({"expected": expected, "actual": actual})
        compact.append({"eligible": ready.compact_review, "has_error": has_error or bool(expected)})
        batch_results.append({"valid": not expected, "blocked": ready.status == "blocked"})
        durations.append(sum(answer["seconds"] for answer in answers))
        results.append({"id": batch["id"], "answers": answers, "expected_findings": sorted(expected),
                        "actual_findings": sorted(actual), "compact": ready.compact_review})
    item_scores = [a["line_item_f1"] for batch in results for a in batch["answers"] if "line_item_f1" in a]
    return {"line_item_f1": sum(item_scores) / len(item_scores) if item_scores else None,
            "group": "golden", "labels_verified": False, "provider": settings.EXTRACTION_PROVIDER, "model": model,
            "scores": golden_metrics(fields=fields, validation=validation, compact=compact,
                                     batches=batch_results, seconds=durations, events=events), "batches": results}



class RoutingProvider(Olmocr):
    """Change only model selection; extraction and checking retain the true page kind."""

    def __init__(self, doc_type: str, strategy: str):
        super().__init__(doc_type)
        self.strategy = strategy

    def model_for(self, page):
        if self.strategy == "base":
            return settings.OLMOCR_MODEL
        if self.strategy == "adapter":
            return settings.OLMOCR_TYPED_MODEL
        return super().model_for(page)


async def _routing_batch(batch: dict, strategy: str) -> dict:
    result = {"id": batch["id"], "tags": batch["tags"], "status": "failed", "documents": []}
    rows = batch["documents"]
    if len(rows) != len(KEYS) or {row["doc_type"] for row in rows} != set(KEYS):
        raise ValueError("Expected one document of each type.")
    for row in rows:
        [doc] = await _ask([row], strategy)
        result["documents"].append(doc)
        metrics = doc["page_metrics"]
        doc["cost_usd"] = routing_cost(metrics, settings.OCR_INPUT_USD_PER_MILLION, settings.OCR_OUTPUT_USD_PER_MILLION)
        failure = next((page["result"] for page in metrics if page["result"] != "ok"), None)
        if failure or not metrics or len(metrics) != len(doc["pages"]):
            result["error"] = failure or next(iter(doc["provider_reasons"].values()), "missing_page_metrics")
            return result
    fields, ready = _evaluate(rows, result["documents"])
    result.update(status="ok", fields=fields, valid=not batch["expected_findings"], blocked=ready.status == "blocked")
    return result


def routing() -> dict:
    if settings.EXTRACTION_PROVIDER != "olmocr":
        sys.exit("Routing requires the configured olmocr provider.")
    if not settings.OLMOCR_TYPED_MODEL:
        sys.exit("Routing requires a configured typed adapter model.")
    batches = golden_set()
    if settings.OLMOCR_MODEL == settings.OLMOCR_TYPED_MODEL:
        sys.exit("Routing requires distinct base and adapter models.")
    strategies = ("base", "adapter", "current")

    async def collect():
        return {mode: [await _routing_batch(batch, mode) for batch in batches] for mode in strategies}

    results = asyncio.run(collect())
    matched = {batch["id"] for batch in batches}
    for attempts in results.values():
        matched &= {item["id"] for item in attempts if item["status"] == "ok"}
    output = {}
    for mode, attempts in results.items():
        categories = {}
        for category in sorted({tag for batch in batches if batch["id"] in matched for tag in batch["tags"]}):
            selected = [item for item in attempts if item["id"] in matched and category in item["tags"]]
            docs = [doc for item in selected for doc in item["documents"]]
            metric = golden_metrics(fields=[field for item in selected for field in item["fields"]],
                                    validation=[], compact=[], batches=selected,
                                    seconds=[doc["seconds"] for doc in docs], events=None)
            categories[category] = {"batches": len(selected), "documents": len(docs),
                                    **{key: metric[key] for key in ("cfem", "silent_error_rate", "frr", "latency_p95_seconds")}}
        models_used = sorted({metric["model"] for item in attempts for doc in item.get("documents", [])
                              for metric in doc.get("page_metrics", []) if metric.get("model")})
        output[mode] = {"reported_models": models_used, "categories": categories, "attempts": attempts,
                        "failures": [item for item in attempts if item["status"] != "ok"]}
    return {"order": list(strategies), "latency_unit": "document", "group": "routing", "labels_verified": False, "provider": "olmocr",
            "configured_models": {"base": settings.OLMOCR_MODEL, "typed_adapter": settings.OLMOCR_TYPED_MODEL},
            "reported_models_source": "provider page metrics (requested model identifiers)",
            "matched_batch_ids": sorted(matched), "strategies": output}

def ask(group: str) -> dict:
    if group == "golden":
        return golden()
    rows = smoke_set() if group == "smoke" else test_set()
    if group == "test":
        require_enough(rows)
    model = model_name()
    if group == "test":
        require_first_time(settings.EXTRACTION_PROVIDER, model)
    if settings.private:
        private_mode.install(settings.service_hosts)
    answers = asyncio.run(_ask(rows))
    by_image = {row["image"]: answer["answer"] for row, answer in zip(rows, answers, strict=True)}
    scores = {"all": report(rows, by_image)}
    for name, kinds in (("typed", {"text"}), ("scan_or_photo", {"image"})):  # v2 answers typed pages only
        if part := [row for row, answer in zip(rows, answers, strict=True) if set(answer["pages"]) <= kinds]:
            scores[name] = report(part, by_image)
    return {"group": group, "provider": settings.EXTRACTION_PROVIDER, "model": model, "scores": scores, "answers": answers}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603, S607


def main(args: list[str]) -> None:
    if args not in (["saved"], ["smoke"], ["test"], ["golden"], ["routing"]) and not (len(args) == 3 and args[:2] == ["golden", "--events"]):
        sys.exit(__doc__)
    events = json.loads(Path(args[2]).read_text(encoding="utf-8")) if len(args) == 3 else None
    result = saved() if args == ["saved"] else golden(events) if args[0] == "golden" else routing() if args == ["routing"] else ask(args[0])
    now, commit = datetime.now().astimezone(), _git("rev-parse", "--short", "HEAD")
    changed = _git("status", "--porcelain", "--", "eval", "finetune", "apps/api", "packages/db", ":!eval/results")
    result = {"at": now.isoformat(timespec="seconds"), "commit": commit, "uncommitted_changes": bool(changed)} | result
    RESULTS.mkdir(exist_ok=True)
    target = RESULTS / f"{now:%Y-%m-%d}-{commit}-{args[0]}.json"
    with target.open("x", encoding="utf-8", newline="\n") as file:  # never over an older result
        file.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    if args[0] in ("golden", "routing"):
        print(f"Saved in {target}")
        return
    for name, score in result["scores"].items():
        print(f"{name}: {score['right']}/{score['fields']} fields right in {score['documents']} documents, "
              f"{score['made_up']} made up, names {score['names_similarity']['average']}")
    print(f"Saved in {target}")


if __name__ == "__main__":
    main(sys.argv[1:])
