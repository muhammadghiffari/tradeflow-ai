"""Pack the scripts into one Kaggle notebook that needs no other files. python build_notebook.py"""
import json

md = lambda s: {"cell_type": "markdown", "metadata": {}, "source": s.splitlines(True)}
code = lambda s: {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.splitlines(True)}
FILES = ["requirements.txt", "schema.py", "score.py", "make_data.py", "make_smoke.py", "train.py", "predict.py", "test_kit.py"]
cells = [md("# TradeFlow: olmOCR fine-tune v2\nRuns from data to score without help. It stops by itself if the 8-document memory test fails.\nBase: `allenai/olmOCR-2-7B-1025`. Data: fictional documents made in this notebook.")]
cells += [code("import os\nos.makedirs('/kaggle/working/ft', exist_ok=True)\n%cd /kaggle/working/ft")]
cells += [code(f"%%writefile {f}\n" + open(f).read()) for f in FILES]
cells += [
    code('''import subprocess, sys, time, os
T0 = time.time()
def start(cmd, gpu=None, log=None):
    env = dict(os.environ, TOKENIZERS_PARALLELISM="false", PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True", HF_HUB_DISABLE_PROGRESS_BARS="1")
    if gpu is not None: env["CUDA_VISIBLE_DEVICES"] = str(gpu)
    print(f"[{(time.time()-T0)/60:.0f} min] {cmd}", flush=True)
    return subprocess.Popen(cmd, shell=True, env=env, stdout=open(log, "w") if log else None, stderr=subprocess.STDOUT)
def done(p, cmd="", log=None, tail=25):
    c = p.wait()
    if log: print("".join([l for l in open(log, errors="ignore") if "it/s" not in l and "s/it" not in l][-tail:]), flush=True)
    assert c == 0, f"failed: {cmd}"
def run(cmd, gpu=None, log=None, tail=25): done(start(cmd, gpu, log), cmd, log, tail)
run("apt-get -qq install -y poppler-utils > /dev/null; pip install -q -r requirements.txt 2>&1 | tail -2; pip install -q -U bitsandbytes 2>&1 | tail -1")
run("python -m pytest -q test_kit.py")
run("nvidia-smi -L; python -c \\"import torch, transformers, peft, bitsandbytes as b; print(torch.__version__, transformers.__version__, peft.__version__, b.__version__)\\"")'''),
    md("## Part A. Data"),
    code('''run("python make_data.py --out data --train 1000 --dev 120")
run("git clone -q --depth 1 --filter=blob:none https://github.com/muhammadghiffari/tradeflow-ai /tmp/repo && python make_smoke.py --repo /tmp/repo --out data; head -8 data/train.jsonl > data/eight.jsonl")
import json, IPython.display as d
for f in ("train", "dev", "smoke"):
    r = json.loads(open(f"data/{f}.jsonl").readline()); d.display(d.Image("data/" + r["image"], width=480)); print(f, json.dumps(r["answer"]))
run("python -c \\"from huggingface_hub import snapshot_download as s; s('allenai/olmOCR-2-7B-1025')\\"")'''),
    md("## Part B. Base model score on GPU 1, memory test on GPU 0\nThe memory test must get at least 7 of 8 documents fully right."),
    code('''base = start("python predict.py --data data/smoke.jsonl --out results/base-smoke.jsonl && python predict.py --data data/dev.jsonl --out results/base-dev.jsonl", 1, "base.log")
run("python train.py --data data --out run/overfit --overfit 8 --max-hours 2", 0, "overfit.log", 60)
run("python predict.py --data data/eight.jsonl --adapter run/overfit/best --out results/eight.jsonl", 0, "eight.log", 5)
run("python score.py data/eight.jsonl results/eight.jsonl --need-perfect=7")
done(base, "base", "base.log", 5)
run("python score.py data/dev.jsonl results/base-dev.jsonl; python score.py data/smoke.jsonl results/base-smoke.jsonl")'''),
    md("## Part C. Full training on both GPUs"),
    code('''run("torchrun --nproc_per_node 2 train.py --data data --out run/v2 --accum 4 --eval-steps 25 --dev-limit 40 --max-hours 5.5", None, "train.log", 120)'''),
    md("## Part D. Compare"),
    code('''a = start("python predict.py --data data/dev.jsonl --adapter run/v2/best --out results/v2-dev.jsonl", 0, "v2dev.log")
run("python predict.py --data data/smoke.jsonl --adapter run/v2/best --out results/v2-smoke.jsonl", 1, "v2smoke.log", 3)
done(a, "v2 dev", "v2dev.log", 3)
print("\\n===== DEV: unseen layouts, 120 documents"); run("python score.py data/dev.jsonl results/base-dev.jsonl results/v2-dev.jsonl")
print("\\n===== SMOKE: other generator, 6 documents"); run("python score.py data/smoke.jsonl results/base-smoke.jsonl results/v2-smoke.jsonl")'''),
    code('''run("rm -rf run/overfit run/v2/checkpoint-*; mkdir -p /kaggle/working/v2 && cp -r run/v2/best run/v2/summary.json results *.log /kaggle/working/v2/ && cp data/*.jsonl /kaggle/working/v2/results/ && rm -rf /kaggle/working/ft/data && ls -la /kaggle/working/v2 /kaggle/working/v2/best")
print(f"total {(time.time()-T0)/3600:.1f} hours")'''),
]
meta = {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}, "language_info": {"name": "python"},
        "kaggle": {"accelerator": "nvidiaTeslaT4", "isGpuEnabled": True, "isInternetEnabled": True, "language": "python", "sourceType": "notebook", "dataSources": []}}
json.dump({"cells": cells, "metadata": meta, "nbformat": 4, "nbformat_minor": 5}, open("tradeflow-olmocr-v2.ipynb", "w"), indent=1)
