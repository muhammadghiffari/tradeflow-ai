"""One notebook that reads handwritten test photos with the base model and v2. python build_handwritten.py <folder with jpg files>"""
import base64, io, json, sys
from pathlib import Path

from PIL import Image

from schema import fit

DOCS = [("BOL-NON_CORRECT", "bill_of_lading"), ("PL-CORRECT", "packing_list"), ("PL-NON_CORRECT", "packing_list"),
        ("INVOICE-CORRECT", "invoice"), ("INVOICE-NON_CORRECT", "invoice")]
code = lambda s: {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.splitlines(True)}
cells = [{"cell_type": "markdown", "metadata": {}, "source": ["# TradeFlow: uji 5 dokumen tulisan tangan\n", "Runtime > Run all, lalu izinkan Google Drive. Tidak ada training."]},
    code("from google.colab import drive\ndrive.mount('/content/drive')\nimport os\nD = '/content/drive/MyDrive/tradeflow-olmocr-v2'\n"
         "assert os.path.exists(D + '/v2/best/adapter_model.safetensors'), 'v2/best tidak ada: pakai akun student'\n"
         "os.makedirs('/content/ht/data', exist_ok=True); os.makedirs(D + '/results', exist_ok=True)\n%cd /content/ht\n!nvidia-smi -L")]
cells += [code(f"%%writefile {f}\n" + open(f).read()) for f in ("requirements.txt", "schema.py", "predict.py")]
images = {}
for name, _ in DOCS:
    b = io.BytesIO(); fit(Image.open(next(Path(sys.argv[1]).glob(name + "*.jpg")))).save(b, "JPEG", quality=92)
    images[name] = base64.b64encode(b.getvalue()).decode()
cells += [code("import base64, json\nDOCS = " + json.dumps(DOCS) + "\nIMAGES = " + json.dumps(images) + '''
with open("data/handwritten.jsonl", "w") as f:
    for name, kind in DOCS:
        open(f"data/{name}.jpg", "wb").write(base64.b64decode(IMAGES[name]))
        f.write(json.dumps({"image": f"{name}.jpg", "doc_type": kind}) + "\\n")'''),
    code('''!pip install -q -r requirements.txt 2>&1 | tail -1; pip install -q -U bitsandbytes 2>&1 | tail -1
import os, shutil, subprocess
env = dict(os.environ, PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True", HF_HUB_DISABLE_PROGRESS_BARS="1")
for name, extra in (("base", []), ("v2", ["--adapter", D + "/v2/best"])):
    out = f"{name}-handwritten.jsonl"
    r = subprocess.run(["python", "predict.py", "--data", "data/handwritten.jsonl", "--out", out, "--batch", "1", *extra], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-3000:]
    shutil.copy(out, D + "/results/" + out)
    print("=====", name); print(open(out).read())
print("ALL DONE")''')]
json.dump({"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "T4", "provenance": []}, "kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}, open("uji-tulis-tangan-colab.ipynb", "w"), indent=1)
