"""Send the fictional sample set through a running TradeFlow, from the upload to the answer of the simulator.

uv run --project apps/api python scripts/try_demo.py https://the-demo.example
Without a user it needs PUBLIC_DEMO. For another installation set DEMO_EMAIL and DEMO_PASSWORD.
"""

import os
import sys
import time
from pathlib import Path

import httpx

SET = Path(__file__).resolve().parents[1] / "eval/integration_fixtures/CIPL_HappyPath_CDP_01"
FILES = {"bill_of_lading": "BL_MAEU-CT-08842.pdf", "packing_list": "PL_ZSI-2026-0614.pdf",
         "invoice": "Invoice_ZSI-2026-0614.pdf"}


def main(address: str) -> None:
    with httpx.Client(base_url=address, headers={"Origin": address}, timeout=60) as client:
        def call(method: str, path: str, **more) -> dict:
            answer = client.request(method, f"/api{path}", **more)
            if answer.is_error:
                sys.exit(f"{method} {path}: {answer.status_code} {answer.text[:300]}")
            return answer.json()

        def wait_for(batch: str, *statuses: str) -> dict:
            end = time.monotonic() + 90
            while (found := call("GET", f"/batches/{batch}"))["status"] not in statuses:
                if time.monotonic() > end:
                    sys.exit(f"still {found['status']} after 90 seconds")
                time.sleep(1)
            return found

        start = time.monotonic()
        if email := os.environ.get("DEMO_EMAIL"):
            call("POST", "/auth/sign-in", json={"email": email, "password": os.environ["DEMO_PASSWORD"]})
        else:
            call("POST", "/auth/demo")
        batch = call("POST", "/batches", data={"doc_types": list(FILES)},
                     files=[("files", (name, (SET / name).read_bytes())) for name in FILES.values()])["id"]
        version = wait_for(batch, "needs_review")["version"]
        page = client.get(f"/batches/{batch}")  # made by the web server, which finds the API by another address
        if page.status_code != 200:
            sys.exit(f"the page of the declaration: {page.status_code}")
        call("POST", f"/batches/{batch}/approve", json={"version": version})
        ended = wait_for(batch, "accepted", "rejected", "failed", "uncertain")["status"]
        said = call("GET", f"/batches/{batch}/submission")
        print(f"{ended}: {said['aju']} {said['reference']}, {time.monotonic() - start:.0f} s")
        if ended != "accepted":
            sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
