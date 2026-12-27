"""Make fictional shipping documents with exact labels.

python make_data.py --out data --train 1200 --dev 150
Dev documents use layouts, label words, companies and addresses that never appear in train.
"""
import argparse, io, json, random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from pdf2image import convert_from_bytes
from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfgen import canvas

from schema import KEYS, fit
from score import number as parse_number

WORDS = {
    "train": dict(
        first=["Sinar", "Cakra", "Mitra", "Bintang", "Karya", "Harapan", "Surya", "Anugerah", "Graha", "Tirta"],
        second=["Nusantara", "Abadi", "Makmur", "Sentosa", "Jaya", "Perkasa", "Lestari", "Mandiri"],
        foreign=["Ningbo Eastfield Tools", "Harbour Peak Trading", "Oakline Components", "Shenzhen Brightway Parts",
                 "Kestrel Industrial", "Taizhou Goldleaf Machinery", "Riverton Fasteners", "Hanil Precision Works"],
        vessels=["OCEAN HERON", "PACIFIC LANTERN", "NORTHERN CREST", "BLUE MERIDIAN", "STAR OF LOMBOK", "EASTERN KITE"],
        ports=["NINGBO, CHINA", "SHANGHAI", "BUSAN, KOREA", "SINGAPORE", "TANJUNG PRIOK, JAKARTA", "TANJUNG PERAK, SURABAYA",
               "HO CHI MINH CITY", "PORT KLANG", "CIKARANG DRY PORT", "QINGDAO"]),
    "dev": dict(
        first=["Lentera", "Rimba", "Samudra", "Pelita", "Wahana"], second=["Buana", "Cemerlang", "Utama", "Gemilang"],
        foreign=["Wenzhou Silverpine Valves", "Alder & Finch Supply", "Daegu Northgate Metals", "Xiamen Clearwater Goods"],
        vessels=["SILVER ALBATROSS", "GOLDEN MONSOON", "CAPE WILLOW"],
        ports=["YANTIAN, CHINA", "KAOHSIUNG", "BELAWAN, MEDAN", "SEMARANG", "LAEM CHABANG", "NHAVA SHEVA"]),
}
LABELS = {
    "bl_number": (["B/L No.", "Bill of Lading No.", "BL Number"], ["Waybill / B/L Ref"]),
    "bl_date": (["Date of Issue", "Place and Date of Issue", "B/L Date"], ["Issued on"]),
    "exporter_name": (["Shipper", "Exporter", "Seller / Exporter"], ["Shipper / Consignor"]),
    "importer_name": (["Consignee", "Importer", "Buyer / Importer"], ["Consigned to"]),
    "vessel_name": (["Vessel", "Ocean Vessel"], ["Vessel Name"]),
    "voyage_number": (["Voyage No.", "Voy. No."], ["Voyage"]),
    "port_of_loading": (["Port of Loading", "POL"], ["Loading Port"]),
    "port_of_discharge": (["Port of Discharge", "POD"], ["Discharge Port"]),
    "packing_list_number": (["Packing List No.", "P/L No."], ["PL Reference"]),
    "document_date": (["Date", "Tanggal", "Issue Date"], ["Dated"]),
    "invoice_number": (["Invoice No.", "Invoice Number", "No. Invoice"], ["Inv. Ref"]),
    "importer_npwp": (["NPWP", "Importer NPWP"], ["Tax ID (NPWP)"]),
    "importer_nib": (["NIB", "Importer NIB"], ["Business ID (NIB)"]),
    "incoterms": (["Incoterm", "Terms of Delivery"], ["Delivery Terms"]),
    "currency": (["Currency", "Mata Uang"], ["Curr."]),
    "total_packages": (["TOTAL PACKAGES", "Total Colli"], ["Total Pkgs"]),
    "gross_weight": (["TOTAL GROSS WEIGHT", "Total G.W."], ["Gross Wt Total"]),
    "net_weight": (["TOTAL NET WEIGHT", "Total N.W."], ["Net Wt Total"]),
    "fob_value": (["FOB Value", "Total FOB"], ["FOB"]), "freight_value": (["Freight", "Ocean Freight"], ["Freight Charge"]),
    "insurance_value": (["Insurance", "Asuransi"], ["Insurance Premium"]), "cif_value": (["CIF Value", "TOTAL CIF"], ["CIF Total"]),
}
OPTIONAL = {"voyage_number", "importer_npwp", "importer_nib", "insurance_value", "freight_value", "incoterms", "net_weight", "bl_date"}
STREETS = {"train": ["JL. INDUSTRI RAYA NO. {n}", "KAWASAN INDUSTRI BLOK {l} NO. {n}", "NO. {n} HARBOUR ROAD", "UNIT {n}, BUILDING {l}", "{n} EAST DOCK STREET"],
           "dev": ["JL. PELABUHAN LAMA KAV. {n}", "LOT {n}{l} FREE TRADE ZONE", "{n} CANAL VIEW ROAD"]}
CITIES = {"train": ["BEKASI 17530", "JAKARTA UTARA 14350", "NINGBO 315100, CHINA", "SURABAYA 60177", "BUSAN 48943"], "dev": ["MEDAN 20411", "XIAMEN 361000, CHINA", "SEMARANG 50174"]}
CLAUSES = ["subject to terms overleaf", "carrier not liable for delay", "weight as declared by shipper", "said to contain", "clause 14(2)",
           "all charges for merchant account", "goods received in apparent good order", "rev. 07/2021", "claims within 3 days", "limit USD 500 per package"]
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def number(rng, low, high, decimals=2):
    value = f"{rng.uniform(low, high):,.{decimals}f}"
    style = rng.choice(["en", "id", "plain", "space"])
    if style == "id":
        return value.translate(str.maketrans(",.", ".,"))
    return value if style == "en" else value.replace(",", "" if style == "plain" else " ")


def date(rng):
    y, m, d = rng.randint(2022, 2026), rng.randint(1, 12), rng.randint(1, 28)
    return rng.choice([f"{d:02d}-{MONTHS[m-1]}-{y}", f"{d:02d}/{m:02d}/{y}", f"{y}-{m:02d}-{d:02d}", f"{d} {MONTHS[m-1].title()} {y}",
                       f"{MONTHS[m-1].title()} {d}, {y}", f"{d:02d}.{m:02d}.{y}"])


def container(rng):
    return "".join(rng.choices("ABCDEFGHJKLMNPRSTW", k=3)) + "U" + rng.choice(["", " "]) + "".join(rng.choices("0123456789", k=7))


def make_values(rng, doc_type, split):
    w = WORDS[split]
    local, foreign = f"PT {rng.choice(w['first'])} {rng.choice(w['second'])}", f"{rng.choice(w['foreign'])} Co., Ltd."
    if rng.random() < .5:
        local, foreign = local.upper(), foreign.upper()
    pol, pod = rng.sample(w["ports"], 2)
    ref = lambda p: p + "".join(rng.choices("0123456789", k=rng.randint(6, 10)))
    unit = rng.choice([" KGS", " KG", " KGM", ""])
    cur = rng.choice(["USD", "EUR", "IDR", "SGD", "CNY"])
    pool = {
        "bl_number": ref(rng.choice(["ABCU", "NVL-", "KST", "OCL-ID-"])), "bl_date": date(rng), "document_date": date(rng),
        "exporter_name": foreign, "importer_name": local, "vessel_name": rng.choice(w["vessels"]),
        "voyage_number": f"{rng.randint(1, 999):03d}{rng.choice('EWNS')}", "port_of_loading": pol, "port_of_discharge": pod,
        "container_numbers": [container(rng) for _ in range(rng.choice([1, 1, 2, 3, 5]))],
        "total_packages": f"{rng.randint(2, 1900)} {rng.choice(['CTNS', 'PKGS', 'PALLETS', 'CARTONS'])}",
        "packing_list_number": ref("PL-"), "invoice_number": ref(rng.choice(["INV/", "CI-", "EX"])),
        "importer_npwp": rng.choice(["".join(rng.choices("0123456789", k=16)), "0{}.{}.{}.{}-{}.000".format(
            rng.randint(1, 9), rng.randint(100, 999), rng.randint(100, 999), rng.randint(1, 9), rng.randint(100, 999))]),
        "importer_nib": "".join(rng.choices("0123456789", k=13)), "incoterms": f"{rng.choice(['FOB', 'CIF', 'CFR', 'EXW'])} {pod.split(',')[0]}",
        "currency": cur,
        "hs_codes": rng.sample(["84807900", "7318.15.90", "3926.90.99", "85369019", "9403.20.90", "40169390"], rng.choice([1, 1, 2])),
    }
    # Keep the totals consistent, as on a real document
    gross, fob, freight, insurance = rng.uniform(900, 60000), rng.uniform(5000, 900000), rng.uniform(200, 9000), rng.uniform(20, 900)
    exact = lambda v, d=2: number(rng, v, v, d)
    pool.update(gross_weight=exact(gross, rng.choice([0, 2, 3])) + unit, net_weight=exact(gross * rng.uniform(.8, .97)) + unit)
    for k, v in dict(fob_value=fob, freight_value=freight, insurance_value=insurance, cif_value=fob + freight + insurance).items():
        pool[k] = rng.choice(["", cur + " "]) + exact(v)
    return {k: None if k in OPTIONAL and rng.random() < .18 else pool[k] for k in KEYS[doc_type]}


def address(rng, split):
    fill = dict(n=rng.randint(1, 240), l=rng.choice("ABCDEFGH"))
    return [rng.choice(STREETS[split]).format(**fill), rng.choice(CITIES[split])][: rng.choice([1, 2, 2])]


def split_total(rng, text, n):
    """Per-row amounts that look right next to the total."""
    total = float(parse_number(text) or 1000)
    parts = [rng.uniform(.6, 1.4) for _ in range(n)]
    return [f"{total * p / sum(parts):,.1f}" for p in parts]


def draw(rng, doc_type, values, split):
    """Four layout families for train, two others for dev."""
    page = rng.choice([A4, letter]); W, H = page
    buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=page)
    font = rng.choice(["Helvetica", "Times-Roman", "Courier"]); size = rng.uniform(7, 9.5)
    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold", "Courier": "Courier-Bold"}[font]
    family = rng.choice(["ruled", "side"]) if split == "dev" else rng.choice(["grid", "columns", "lines", "form"])
    label = lambda k: rng.choice(LABELS[k][split == "dev"])
    clip = lambda text, width, f, z: text if c.stringWidth(text, f, z) <= width else text[: int(len(text) * width / c.stringWidth(text, f, z))]
    totals = [k for k in ("total_packages", "net_weight", "gross_weight", "fob_value", "freight_value", "insurance_value", "cif_value") if k in values]
    head = [k for k in values if k not in totals and k not in ("container_numbers", "hs_codes")]
    rng.shuffle(head)
    rows = []
    for k in head:
        if values[k]:
            extra = address(rng, split) if k in ("exporter_name", "importer_name") and rng.random() < .8 else []
            rows.append((label(k), [str(values[k])] + extra))
    # Look-alike values that are not asked for
    rows.insert(rng.randint(0, len(rows)), (rng.choice(["Booking No.", "PO No.", "Reference", "Job File"]), ["BK" + "".join(rng.choices("0123456789", k=8))]))
    rows.insert(rng.randint(0, len(rows)), ("Place of Receipt", [rng.choice(["CFS WAREHOUSE 4", "CY TERMINAL 2"])]))
    if doc_type != "invoice":
        rows.append(("Notify Party", [rng.choice(["SAME AS CONSIGNEE", "SEE ATTACHED"])]))
        if rng.random() < .5:
            rows.append(("Final Destination", [rng.choice(WORDS[split]["ports"])]))
    name, text = rng.choice([("Payment Terms", "T/T 30 DAYS"), ("Movement", "FCL/FCL"), ("Freight Terms", "FREIGHT PREPAID"), ("Freight Terms", "FREIGHT COLLECT")])
    rows.append((name, [text]))
    title = {"bill_of_lading": "BILL OF LADING", "packing_list": "PACKING LIST", "invoice": "COMMERCIAL INVOICE"}[doc_type]
    c.setFont(bold, rng.uniform(13, 19)); c.drawString(rng.choice([40, W / 2 - 80, W - 250]), H - 46, title)
    line, left, right = size + 2.5, 40, W / 2 + 8
    y = H - 78
    if family in ("grid", "columns", "form", "side"):
        inner = W / 2 - 56
        for i in range(0, len(rows), 2):
            pair = rows[i:i + 2]; tall = max(len(v) for _, v in pair)
            beside = family in ("form", "side")
            height = line * (tall + (0 if beside else 1)) + 9
            for x, (name, lines) in zip((left, right), pair):
                if family in ("grid", "side"):
                    c.setLineWidth(.5); c.rect(x - 4, y - height + line, W / 2 - 46, height)
                c.setFont(bold, size - 1); c.drawString(x, y, clip(name, inner * .36 if beside else inner, bold, size - 1))
                c.setFont(font, size)
                for j, text in enumerate(lines):
                    vx, vy = (x + inner * .38, y - line * j) if beside else (x, y - line * (j + 1))
                    z = min(size, size * (inner * (.62 if beside else 1)) / max(1, c.stringWidth(text, font, size)))
                    c.setFont(font, z); c.drawString(vx, vy, text)
            y -= height + (0 if family in ("grid", "side") else 3)
    else:
        for name, lines in rows:
            if family == "lines":
                c.setFont(font, size); c.drawString(left, y, f"{name}: {lines[0]}")
                for text in lines[1:]:
                    y -= line; c.drawString(left + 60, y, text)
            else:
                c.setFont(font, size); c.drawString(left, y, name)
                for j, text in enumerate(lines):
                    c.drawRightString(W - 40, y - line * j, text)
                y -= line * (len(lines) - 1); c.setLineWidth(.3); c.line(left, y - 4, W - 40, y - 4)
            y -= line + 5
    # Items
    y -= 18; c.setLineWidth(.6); c.line(left, y + line + 2, W - 40, y + line + 2)
    goods = ["STEEL BRACKETS", "PLASTIC HOUSINGS", "OFFICE FURNITURE", "RUBBER SEALS", "MOLD COMPONENTS", "STAINLESS FASTENERS"] if split == "train" else ["CERAMIC VALVES", "ALUMINIUM PROFILES", "PUMP PARTS"]
    boxes = "container_numbers" in values
    items = values["container_numbers"] if boxes else values["hs_codes"] + ([rng.choice(values["hs_codes"])] if rng.random() < .4 else [])
    main = "gross_weight" if boxes else "fob_value"
    amounts = split_total(rng, values[main] or "1000", len(items)); nets = split_total(rng, values.get("net_weight") or "900", len(items))
    names = (["Container No. / Seal", "Description of Goods", "Pkgs", "Net Wt", "Gross Wt"] if boxes else ["HS Code", "Description of Goods", "Qty", "Unit Price", "Amount"])
    if boxes and doc_type == "bill_of_lading":
        names[3] = "CBM"; nets = [f"{rng.uniform(5, 68):.1f}" for _ in items]
    xs = [left, 170, W * .6, W * .77, W - 40]
    c.setFont(bold, size - .5)
    for i, (x, name) in enumerate(zip(xs, names)):
        (c.drawString if i < 2 else c.drawRightString)(x, y, name)
    c.setFont(font, size)
    for item, amount, net in zip(items, amounts, nets):
        y -= line + 4
        c.drawString(xs[0], y, item); c.drawString(xs[1], y, rng.choice(goods)); c.drawRightString(xs[2], y, str(rng.randint(2, 400)))
        c.drawRightString(xs[3], y, net if boxes else f"{rng.uniform(1, 90):.2f}"); c.drawRightString(xs[4], y, amount)
        if boxes:
            y -= line; c.drawString(left + 8, y, f"Seal: SL{rng.randint(100000, 999999)}")
    y -= line + 6; c.line(left, y + line, W - 40, y + line)
    # Totals: a list on the right, or one row under the table
    if boxes and rng.random() < .45 and all(values[k] for k in totals):
        c.setFont(bold, size - .5); c.drawString(left, y, f"TOTAL ({len(items)} CNTRS)")
        c.drawRightString(xs[2], y, values["total_packages"])
        if "net_weight" in totals:
            c.drawRightString(xs[3], y, values["net_weight"])
        c.drawRightString(xs[4], y, values["gross_weight"]); y -= line + 6
    else:
        for k in totals:
            if values[k]:
                c.setFont(rng.choice([font, bold]), size); c.drawString(W / 2 - 30, y, label(k)); c.drawRightString(W - 40, y, values[k]); y -= line + 4
    # Small print, as on the lower half of real forms
    c.setFont(font, 6); y -= 8
    while y > 60 and rng.random() < .93:
        c.drawString(left, y, clip(" ".join(rng.choices(CLAUSES, k=9)), W - 80, font, 6)); y -= 9
    c.drawString(left, 24, "FICTIONAL DOCUMENT FOR MODEL TESTING"); c.save()
    return convert_from_bytes(buf.getvalue(), dpi=150)[0].convert("RGB")


def degrade(rng, image):
    if rng.random() < .25:
        return image
    if rng.random() < .6:
        image = image.rotate(rng.uniform(-1.8, 1.8), expand=False, fillcolor="white", resample=Image.BICUBIC)
    if rng.random() < .3:
        d = Image.new("RGBA", image.size, (0, 0, 0, 0)); ImageDraw.Draw(d).text((image.width * .25, image.height * .4), rng.choice(["COPY", "DRAFT", "ORIGINAL"]), fill=(120, 120, 120, 60), font_size=image.width // 7)
        image = Image.alpha_composite(image.convert("RGBA"), d.rotate(rng.uniform(15, 40))).convert("RGB")
    if rng.random() < .4:
        image = image.filter(ImageFilter.GaussianBlur(rng.uniform(.3, .9)))
    if rng.random() < .5:
        a = np.asarray(image, np.float32); a = a * rng.uniform(.82, 1) + np.random.default_rng(rng.randrange(2**32)).normal(0, rng.uniform(2, 9), a.shape)
        image = Image.fromarray(a.clip(0, 255).astype(np.uint8))
    if rng.random() < .5:
        b = io.BytesIO(); image.save(b, "JPEG", quality=rng.randint(45, 85)); image = Image.open(b).convert("RGB")
    return image


def build(out: Path, split: str, n: int, seed: int):
    rng = random.Random(f"{seed}-{split}"); (out / split).mkdir(parents=True, exist_ok=True)
    with open(out / f"{split}.jsonl", "w") as f:
        for i in range(n):
            t = list(KEYS)[i % 3]; v = make_values(rng, t, split); name = f"{split}/{i:05d}.jpg"
            fit(degrade(rng, draw(rng, t, v, split))).save(out / name, quality=92)
            f.write(json.dumps({"image": name, "doc_type": t, "answer": v}) + "\n")
    print(split, n)


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--out", type=Path, default=Path("data")); a.add_argument("--train", type=int, default=1200)
    a.add_argument("--dev", type=int, default=150); a.add_argument("--seed", type=int, default=7); a = a.parse_args()
    build(a.out, "train", a.train, a.seed); build(a.out, "dev", a.dev, a.seed)
