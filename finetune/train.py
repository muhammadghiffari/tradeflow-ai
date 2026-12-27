"""QLoRA fine-tuning for document extraction.

Small test:  python train.py --data data --out run/overfit --overfit 8
Full run:    python train.py --data data --out run/v2
Two GPUs:    torchrun --nproc_per_node 2 train.py --data data --out run/v2 --accum 4
"""
import argparse, json, os, random, time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor, BitsAndBytesConfig, EarlyStoppingCallback, Trainer, TrainerCallback, TrainingArguments, set_seed

from schema import chat, fit

# Language layers only. The vision encoder already reads well and stays frozen.
TARGETS = r".*language_model.*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)"


def load(path: Path, limit: int | None = None) -> list[dict]:
    rows = [json.loads(line) for line in open(path)]
    for r in rows:
        r["image"] = str(path.parent / r["image"])
    return rows[:limit]


class TimeLimit(TrainerCallback):
    """Stop in time to save and score, before the Kaggle session ends."""

    def __init__(self, hours):
        self.end = time.time() + hours * 3600

    def on_step_end(self, args, state, control, **_):
        if state.global_step == 20:
            print(f"20 steps done. Expected total: {state.max_steps * (time.time() - self.start) / 20 / 3600:.1f} hours without evaluation", flush=True)
        if time.time() > self.end:
            control.should_evaluate = control.should_save = control.should_training_stop = True

    def on_train_begin(self, *_, **__):
        self.start = time.time()


class Collator:
    """Only the answer is trained. The prompt and image tokens get the label -100."""

    def __init__(self, processor):
        self.p = processor
        self.p.tokenizer.padding_side = "right"

    def __call__(self, rows):
        images = [fit(Image.open(r["image"])) for r in rows]
        full, start = [], []
        for r in rows:
            answer = json.dumps(r["answer"], ensure_ascii=False)
            full.append(self.p.apply_chat_template(chat(r["doc_type"], answer), tokenize=False))
            start.append(self.p.apply_chat_template(chat(r["doc_type"]), tokenize=False, add_generation_prompt=True))
            assert full[-1].startswith(start[-1]), "chat template changed: the prompt is not a prefix of the full text"
        batch = self.p(text=full, images=images, return_tensors="pt", padding=True)
        labels = batch["input_ids"].clone()
        labels[batch["attention_mask"] == 0] = -100
        for i, text in enumerate(start):
            n = self.p(text=[text], images=[images[i]], return_tensors="pt")["input_ids"].shape[1]
            labels[i, :n] = -100
        batch["labels"] = labels
        return batch


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--model", default="allenai/olmOCR-2-7B-1025"); a.add_argument("--data", type=Path, default=Path("data")); a.add_argument("--out", type=Path, required=True)
    a.add_argument("--rank", type=int, default=16); a.add_argument("--lr", type=float, default=1e-4); a.add_argument("--epochs", type=float, default=2)
    a.add_argument("--accum", type=int, default=8); a.add_argument("--eval-steps", type=int, default=25); a.add_argument("--dev-limit", type=int, default=60)
    a.add_argument("--overfit", type=int, default=0, help="train on this many documents and check that the model can learn them")
    a.add_argument("--max-steps", type=int, default=-1); a.add_argument("--max-hours", type=float, default=6); a.add_argument("--no-4bit", action="store_true"); a.add_argument("--resume", action="store_true")
    a = a.parse_args(); set_seed(7)

    processor = AutoProcessor.from_pretrained(a.model)
    kwargs = {}
    if not a.no_4bit:
        kwargs = dict(dtype=torch.float16, device_map={"": int(os.environ.get("LOCAL_RANK", 0))}, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16))
    model = AutoModelForImageTextToText.from_pretrained(a.model, **kwargs)
    if not a.no_4bit:
        # Not prepare_model_for_kbit_training: it turns the embeddings into float32 and costs about 2 GB on a 16 GB card.
        model.requires_grad_(False)
        model.config.use_cache = False
        model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, target_modules=TARGETS, task_type="CAUSAL_LM"))
    model.print_trainable_parameters()
    assert not any("visual" in n for n, p in model.named_parameters() if p.requires_grad), "the vision encoder must stay frozen"

    train, dev = load(a.data / "train.jsonl"), load(a.data / "dev.jsonl", a.dev_limit)
    if a.overfit:
        train = train[:a.overfit]; dev = train; a.epochs, a.accum, a.eval_steps = 25, 1, 50
    random.Random(7).shuffle(train)
    collator = Collator(processor)
    probe = collator([train[0]]); kept = int((probe["labels"] != -100).sum())
    print(f"tokens in one document: {probe['input_ids'].numel()}, trained on: {kept}")
    print("trained text:", processor.tokenizer.decode(probe["labels"][probe["labels"] != -100]))

    gpus = int(os.environ.get("WORLD_SIZE", 1))
    steps = a.max_steps if a.max_steps > 0 else max(1, int(len(train) * a.epochs / (a.accum * gpus)))
    trainer = Trainer(
        model=model, train_dataset=train, eval_dataset=dev, data_collator=collator,
        callbacks=[TimeLimit(a.max_hours)] + ([] if a.overfit else [EarlyStoppingCallback(early_stopping_patience=4)]),
        args=TrainingArguments(
            output_dir=str(a.out), max_steps=steps, learning_rate=a.lr, lr_scheduler_type="cosine", warmup_steps=max(1, steps // 20),
            per_device_train_batch_size=1, per_device_eval_batch_size=1, gradient_accumulation_steps=a.accum, max_grad_norm=1.0,
            fp16=not a.no_4bit, gradient_checkpointing=not a.no_4bit, gradient_checkpointing_kwargs={"use_reentrant": False},
            eval_strategy="steps", eval_steps=a.eval_steps, save_strategy="steps", save_steps=a.eval_steps, save_total_limit=2,
            load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
            prediction_loss_only=True, ddp_find_unused_parameters=False, logging_steps=5, remove_unused_columns=False, report_to="none", seed=7))
    before = trainer.evaluate()["eval_loss"]
    trainer.train(resume_from_checkpoint=a.resume or None)
    after = trainer.evaluate()["eval_loss"]
    if not trainer.is_world_process_zero():
        return
    model.save_pretrained(a.out / "best"); processor.save_pretrained(a.out / "best")
    (a.out / "summary.json").write_text(json.dumps({"args": {k: str(v) for k, v in vars(a).items()}, "steps": trainer.state.global_step,
        "dev_loss_before": before, "dev_loss_after": after, "log": trainer.state.log_history}, indent=1))
    print(f"dev loss {before:.4f} -> {after:.4f}. Adapter: {a.out / 'best'}")


if __name__ == "__main__":
    main()
