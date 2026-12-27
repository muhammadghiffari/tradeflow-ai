"""Label file for the 6 fictional documents in eval/integration_fixtures.

These come from another generator than make_data.py, so they check the model on layouts it never saw.
Labels were typed from the text layer of the PDFs. python make_smoke.py --repo .. --out data
"""
import argparse, json
from pathlib import Path

from pdf2image import convert_from_path

from schema import KEYS, fit

A, B = "CIPL_HappyPath_CDP_01/", "CIPL_Rejected_CDP_01/"
ZJ, CK = "ZHEJIANG SUNRISE INDUSTRIAL CO., LTD.", "PT. CAKRA MANUFAKTUR INDONESIA"
GZ, NK = "GUANGZHOU EVERBRIGHT CHEMICALS & HARDWARE CO., LTD.", "PT. NUSANTARA KIMIA PRATAMA"
BOX_A, BOX_B = ["MRKU1234567", "MRKU2345678", "MRKU3456789"], ["EGHU1122334", "EGHU3344556"]
POD = "CIKARANG DRY PORT, INDONESIA (IDJBK)"
ROWS = [
    (A + "BL_MAEU-CT-08842.pdf", "bill_of_lading", ["MAEU-CT-08842", "12-JUN-2026", ZJ, CK, "MAERSK NINGBO", "118W", "NINGBO, CHINA (CNNGB)", POD, BOX_A, "480 CTNS", "16250.0 KGS"]),
    (A + "PL_ZSI-2026-0614.pdf", "packing_list", ["ZSI-2026-0614-PL", "10-JUN-2026", ZJ, CK, "MAEU-CT-08842", BOX_A, "480 CARTONS", "15290.0", "16250.0"]),
    (A + "Invoice_ZSI-2026-0614.pdf", "invoice", ["ZSI-2026-0614", "10-JUN-2026", ZJ, CK, "01.234.567.8-407.000", "8120012345678", "CIF CIKARANG DRY PORT", "USD", "USD 150,625.00", "USD 4,500.00", "USD 325.00", "USD 155,450.00", ["84807900"]]),
    (B + "BL_EGLV560500223104.pdf", "bill_of_lading", ["EGLV560500223104", "03-JUL-2026", GZ, NK, "EVERGREEN SPRING", "0088E", "SHANGHAI, CHINA (CNSHA)", POD, BOX_B, "500 CTNS", "8960.0 KGS"]),
    (B + "PL_GEC-2026-0311.pdf", "packing_list", ["GEC-2026-0311-PL", "01-JUL-2026", GZ, NK, "EGLV560500223104", BOX_B, "480 CARTONS", "8350.0", "8960.0"]),
    (B + "Invoice_GEC-2026-0311.pdf", "invoice", ["GEC-2026-0311", "01-JUL-2026", GZ, NK, "02.345.678.9-408.000", "812001234567", "CIF CIKARANG DRY PORT", "USD", "USD 13,600.00", "USD 950.00", "USD 68.00", "USD 12,500.00", ["731990"]]),
]
a = argparse.ArgumentParser(); a.add_argument("--repo", type=Path, default=Path("..")); a.add_argument("--out", type=Path, default=Path("data")); a = a.parse_args()
(a.out / "smoke").mkdir(parents=True, exist_ok=True)
with open(a.out / "smoke.jsonl", "w") as f:
    for i, (path, kind, values) in enumerate(ROWS):
        assert len(values) == len(KEYS[kind]), path
        fit(convert_from_path(a.repo / "eval/integration_fixtures" / path, dpi=150)[0]).save(a.out / f"smoke/{i}.jpg", quality=95)
        f.write(json.dumps({"image": f"smoke/{i}.jpg", "doc_type": kind, "answer": dict(zip(KEYS[kind], values))}) + "\n")
