"""Smaller run for one Colab GPU. Every stage is saved to Google Drive, so "Run all" again continues where it stopped."""
import json

code = lambda s: {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.splitlines(True)}
FILES = ["requirements.txt", "schema.py", "score.py", "make_data.py", "make_smoke.py", "train.py", "predict.py", "test_kit.py"]
cells = [{"cell_type": "markdown", "metadata": {}, "source": ["# TradeFlow: olmOCR fine-tune v2, Colab version\n", "400 fictional documents, one GPU. If it stops, choose Runtime > Run all again."]},
    code("from google.colab import drive\ndrive.mount('/content/drive')\nimport os\nD = '/content/drive/MyDrive/tradeflow-olmocr-v2'\nos.makedirs(D + '/results', exist_ok=True); os.makedirs('/content/ft/results', exist_ok=True)\n%cd /content/ft\n!nvidia-smi -L")]
cells += [code(f"%%writefile {f}\n" + open(f).read()) for f in FILES]
cells += [code('''import subprocess, time, os, glob, shutil
T0 = time.time()
def run(cmd, log=None):
    print(f"[{(time.time()-T0)/60:.0f} min] {cmd}", flush=True)
    env = dict(os.environ, TOKENIZERS_PARALLELISM="false", PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True", HF_HUB_DISABLE_PROGRESS_BARS="1", PYTHONUNBUFFERED="1")
    p = subprocess.Popen(cmd, shell=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore")
    tail = []
    for line in p.stdout:
        line = line.split("\\r")[-1].rstrip()
        if not line or "it/s" in line or "s/it" in line or "Warning" in line: continue
        tail.append(line); print(line[:400], flush=True)
    if log: open(f"{D}/{log}", "a").write("\\n".join(tail) + "\\n")
    assert p.wait() == 0, f"failed: {cmd}"
def once(name, cmd):
    """Skip a prediction that is already on Drive."""
    if os.path.exists(f"{D}/results/{name}.jsonl"):
        shutil.copy(f"{D}/results/{name}.jsonl", f"results/{name}.jsonl"); print("already done:", name); return
    run(f"{cmd} --out results/{name}.jsonl"); shutil.copy(f"results/{name}.jsonl", f"{D}/results/{name}.jsonl")
run("apt-get -qq install -y poppler-utils > /dev/null 2>&1; pip install -q -r requirements.txt 2>&1 | tail -1; pip install -q -U bitsandbytes 2>&1 | tail -1")
run("python -m pytest -q test_kit.py")
run("python make_data.py --out data --train 400 --dev 60")
run("rm -rf /tmp/repo; git clone -q --depth 1 --filter=blob:none https://github.com/muhammadghiffari/tradeflow-ai /tmp/repo && python make_smoke.py --repo /tmp/repo --out data; head -8 data/train.jsonl > data/eight.jsonl")'''),
code('''if not os.path.exists(D + "/memory_test_passed"):
    run("python train.py --data data --out run/overfit --overfit 8 --max-steps 120 --max-hours 1.5", "overfit.log")
    run("python predict.py --data data/eight.jsonl --adapter run/overfit/best --out results/eight.jsonl")
    run("python score.py data/eight.jsonl results/eight.jsonl --need-perfect=7", "scores.log")
    open(D + "/memory_test_passed", "w").write("ok")'''),
code('''once("base-smoke", "python predict.py --data data/smoke.jsonl")
once("base-dev", "python predict.py --data data/dev.jsonl")
run("python score.py data/dev.jsonl results/base-dev.jsonl; python score.py data/smoke.jsonl results/base-smoke.jsonl", "scores.log")'''),
code('''if not os.path.exists(D + "/v2/summary.json"):
    more = " --resume" if glob.glob(D + "/v2/checkpoint-*") else ""
    run(f"python train.py --data data --out {D}/v2 --epochs 1.5 --accum 8 --eval-steps 10 --dev-limit 24 --max-hours 4{more}", "train.log")'''),
code('''once("v2-smoke", f"python predict.py --data data/smoke.jsonl --adapter {D}/v2/best")
once("v2-dev", f"python predict.py --data data/dev.jsonl --adapter {D}/v2/best")
print("===== DEV: unseen layouts, 60 documents"); run("python score.py data/dev.jsonl results/base-dev.jsonl results/v2-dev.jsonl", "scores.log")
print("===== SMOKE: other generator, 6 documents"); run("python score.py data/smoke.jsonl results/base-smoke.jsonl results/v2-smoke.jsonl", "scores.log")
print("ALL DONE")''')]
json.dump({"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "T4", "provenance": []}, "kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 0}, open("tradeflow-olmocr-v2-colab.ipynb", "w"), indent=1)
