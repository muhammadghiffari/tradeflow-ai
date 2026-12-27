"""Score raw answers against labels. Exact match after normalising. No credit for partial text.

python score.py data/dev.jsonl results/base.jsonl results/v2.jsonl
"""
import json, re, sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from schema import DATES, IDS, KEYS, LISTS, NUMBERS

MONTH = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def number(text):
    s = re.sub(r"[^\d.,]", "", str(text)).strip(".,")
    if not s:
        return None
    if "." in s and "," in s:
        mark = max(s.rfind("."), s.rfind(","))
        s = re.sub(r"[.,]", "", s[:mark]) + "." + s[mark + 1:]
    elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", s):
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".")
    try:
        return Decimal(s).normalize()
    except InvalidOperation:
        return None


def date(text):
    s = str(text).lower()
    if m := re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        return tuple(map(int, m.groups()))
    if m := re.search(r"(\d{1,2})[ /.-]+([a-z]{3})[a-z]*[ /.,-]+(\d{4})", s):
        return (int(m[3]), MONTH.get(m[2]), int(m[1]))
    if m := re.search(r"([a-z]{3})[a-z]* (\d{1,2}),? (\d{4})", s):
        return (int(m[3]), MONTH.get(m[1]), int(m[2]))
    if m := re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s):
        return (int(m[3]), int(m[2]), int(m[1]))
    return s


def norm(key, value):
    if value is None or value == "" or value == []:
        return None
    if key in LISTS:
        items = set(map(str, value)) if isinstance(value, list) else set(re.split(r"[,;\n]", str(value)))
        return tuple(sorted(re.sub(r"[^A-Z0-9]", "", str(v).upper()) for v in items))
    if key in NUMBERS:
        return number(value) or str(value)
    if key in DATES:
        return date(value)
    if key in IDS:
        return re.sub(r"[\s.\-/]", "", str(value).upper())
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def parse(raw):
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m[0]) if m else None
        return d if isinstance(d, dict) else None
    except json.JSONDecodeError:
        return None


def judge(key, truth, predicted):
    t, p = norm(key, truth), norm(key, predicted)
    if t == p:
        return "right"
    return "invented" if t is None else "missing" if p is None else "wrong"


def score(labels, answers):
    fields = {}
    valid = 0
    for r in labels:
        d = parse(answers.get(r["image"], "")); valid += d is not None
        for k in KEYS[r["doc_type"]]:
            fields[r["image"], k] = judge(k, r["answer"].get(k), (d or {}).get(k)) if d is not None else "wrong"
    return fields, valid


def main(label_file, *files, need_perfect=0):
    labels = [json.loads(line) for line in open(label_file)]; first = None
    for path in files:
        answers = {x["image"]: x["raw"] for x in map(json.loads, open(path))}
        if missing := [r["image"] for r in labels if r["image"] not in answers]:
            sys.exit(f"{path}: no answer for {len(missing)} documents, for example {missing[0]}")
        fields, valid = score(labels, answers); n = len(fields); count = defaultdict(int); by = defaultdict(list)
        for (_, k), v in fields.items():
            count[v] += 1; by[k].append(v == "right")
        perfect = sum(all(fields[r["image"], k] == "right" for k in KEYS[r["doc_type"]]) for r in labels)
        print(f"\n{path}\n  documents {len(labels)}, readable JSON {valid}, all fields right {perfect}")
        print(f"  fields right {count['right']}/{n} ({count['right']/n:.1%}), wrong {count['wrong']}, missing {count['missing']}, invented {count['invented']}")
        print("  weakest:", ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(by.items(), key=lambda x: sum(x[1]) / len(x[1]))[:6]))
        if first is None:
            first = fields
        else:
            better = sum(first[i] != "right" and fields[i] == "right" for i in fields); worse = sum(first[i] == "right" and fields[i] != "right" for i in fields)
            print(f"  against {files[0]}: fixed {better} fields, broke {worse}")


    if perfect < need_perfect:
        sys.exit(f"STOP: only {perfect} documents are fully right, {need_perfect} needed")


if __name__ == "__main__":
    need = [int(x.split("=")[1]) for x in sys.argv if x.startswith("--need-perfect=")]
    main(*[x for x in sys.argv[1:] if not x.startswith("--")], need_perfect=need[0] if need else 0)
