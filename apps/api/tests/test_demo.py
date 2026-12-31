"""The rights to the carrier forms in eval/fixtures are not clear, so the demo may neither offer nor know them."""

import hashlib
import json

from src.config import REPO
from src.modules.extraction.providers.stub import RECORDED

SETS = REPO / "eval/integration_fixtures"


def _hashes(folder):
    return {hashlib.sha256(path.read_bytes()).hexdigest() for path in folder.rglob("*.pdf")}


def test_the_demo_has_no_carrier_form():
    carrier, sample = _hashes(REPO / "eval/fixtures"), _hashes(SETS)

    golden = _hashes(REPO / "eval/fixtures/golden_v1")
    assert len(carrier - golden) == 8
    assert len(golden) == 30
    assert not carrier & (sample | set(RECORDED))
    assert set(RECORDED) <= sample  # every recorded answer belongs to a fictional file


def test_no_file_of_the_demo_points_to_the_carrier_forms():
    web = [path for part in ("src", "e2e") for path in (REPO / "apps/web" / part).rglob("*.ts*")]
    files = [REPO / "demo.py", REPO / "README.md", *web]

    assert len(web) > 20
    assert [path for path in files if "eval/fixtures" in path.read_text(encoding="utf-8")] == []
    assert "eval/fixtures" not in json.dumps(RECORDED)
