"""Run a model on labelled or unlabelled documents and save the raw answers.

python predict.py --data data/dev.jsonl --out results/base.jsonl
python predict.py --data data/dev.jsonl --out results/v2.jsonl --adapter run/v2/best
"""
import argparse, json, time
from pathlib import Path

import torch
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig

from schema import chat, fit

a = argparse.ArgumentParser()
a.add_argument("--model", default="allenai/olmOCR-2-7B-1025"); a.add_argument("--adapter"); a.add_argument("--data", type=Path, required=True)
a.add_argument("--out", type=Path, required=True); a.add_argument("--limit", type=int); a.add_argument("--no-4bit", action="store_true"); a.add_argument("--max-new-tokens", type=int, default=700); a.add_argument("--batch", type=int, default=4)
a = a.parse_args()

processor = AutoProcessor.from_pretrained(a.model)
kwargs = {} if a.no_4bit else dict(dtype=torch.float16, device_map={"": 0}, quantization_config=BitsAndBytesConfig(
    load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16))
model = AutoModelForImageTextToText.from_pretrained(a.model, **kwargs)
if a.adapter:
    from peft import PeftModel
    model = PeftModel.from_pretrained(model, a.adapter)
model.eval()

processor.tokenizer.padding_side = "left"  # needed to generate in batches
a.out.parent.mkdir(parents=True, exist_ok=True)
rows = [json.loads(line) for line in open(a.data)][:a.limit]
with open(a.out, "w") as f, torch.inference_mode():
    for i in range(0, len(rows), a.batch):
        part = rows[i:i + a.batch]
        text = [processor.apply_chat_template(chat(r["doc_type"]), tokenize=False, add_generation_prompt=True) for r in part]
        images = [fit(Image.open(a.data.parent / r["image"])) for r in part]
        x = processor(text=text, images=images, return_tensors="pt", padding=True).to(model.device)
        t = time.time(); y = model.generate(**x, max_new_tokens=a.max_new_tokens, do_sample=False)
        for r, raw in zip(part, processor.batch_decode(y[:, x["input_ids"].shape[1]:], skip_special_tokens=True)):
            f.write(json.dumps({"image": r["image"], "raw": raw, "seconds": round((time.time() - t) / len(part), 1)}) + "\n")
        f.flush(); print(i + len(part), "/", len(rows), raw[:80].replace("\n", " "), flush=True)
