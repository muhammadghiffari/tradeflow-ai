"""Read one document with the local model and save the result with its time.

uv run python -m src.modules.extraction.try_local <pdf> <doc_type> [folder]
doc_type: bill_of_lading, packing_list or invoice. The result holds the content of the document: use a fictional one.
"""

import asyncio
import hashlib
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ... import private_mode
from ...config import REPO, settings
from .checks import check_document
from .pages import read_pages
from .providers import provider_for
from .schema import KEYS
from .service import storable


def main(args: list[str]) -> None:
    if len(args) not in (2, 3) or args[1] not in KEYS:
        sys.exit(__doc__)
    if not settings.private:
        sys.exit("Set EXTRACTION_PROVIDER=ollama in .env first.")
    private_mode.install(settings.service_hosts)
    path, doc_type = Path(args[0]), args[1]

    pages = read_pages(path)
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    started = time.perf_counter()
    extraction = asyncio.run(provider_for(doc_type, sha256).extract(pages))
    seconds = round(time.perf_counter() - started, 1)

    checked = check_document(doc_type, {key: field.value for key, field in extraction.fields.items()}, pages)
    now = datetime.now().astimezone()
    result = {
        "at": now.isoformat(timespec="seconds"), "model": settings.OLLAMA_MODEL, "file": path.name, "sha256": sha256,
        "doc_type": doc_type, "pages": [page.kind for page in pages], "seconds": seconds,
        "fields": {key: {"answer": storable(extraction.fields[key].value), "provider_reason": extraction.fields[key].reason,
                         "status": field.status, **asdict(field)} for key, field in checked.items()},
    }
    target = Path(args[2]) if len(args) == 3 else REPO / "docs/evidence"
    target.mkdir(parents=True, exist_ok=True)
    target /= f"ollama-{now:%Y-%m-%d-%H%M%S}.json"
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ok = sum(field.status == "ok" for field in checked.values())
    print(f"{ok} of {len(checked)} fields ok, {seconds} s, saved in {target}")
    if reasons := {field.reason for field in extraction.fields.values() if field.reason}:
        print("The model gave no answer:", ", ".join(sorted(reasons)))


if __name__ == "__main__":
    main(sys.argv[1:])
