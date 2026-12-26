from __future__ import annotations

import argparse
import gc
import inspect
import json
import time
from pathlib import Path
from typing import Any

import torch
from datasets import Dataset
from peft import LoraConfig, PeftModel, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import DPOConfig, DPOTrainer, SFTConfig, SFTTrainer


def _filter_kwargs(cls: type, kwargs: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(cls.__init__)
    return {k: v for k, v in kwargs.items() if k in sig.parameters}


def _latest_checkpoint(ckpt_dir: Path) -> str | None:
    if not ckpt_dir.exists():
        return None
    ckpts = sorted(
        (p for p in ckpt_dir.glob("checkpoint-*") if p.is_dir()),
        key=lambda p: int(p.name.split("-")[-1]) if p.name.split("-")[-1].isdigit() else -1,
    )
    return str(ckpts[-1]) if ckpts else None


def _resolve_adapter_dir(adapter_dir: Path) -> Path | None:
    if (adapter_dir / "adapter_config.json").exists():
        return adapter_dir
    nested = adapter_dir / "default"
    if (nested / "adapter_config.json").exists():
        return nested
    return None


def _clear_cuda() -> None:
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _load_base_4bit(model_id: str, use_bf16: bool):
    compute_dtype = torch.bfloat16 if use_bf16 else torch.float16
    bnb_cfg = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=compute_dtype,
    )
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    model = AutoModelForCausalLM.from_pretrained(
        model_id,
        quantization_config=bnb_cfg,
        device_map={"": 0} if torch.cuda.is_available() else "auto",
        torch_dtype=compute_dtype,
    )
    model.config.use_cache = False
    return model, tokenizer


def _eval_arm(
    arm_name: str,
    model_id: str,
    adapter_dir: Path | None,
    eval_rows: list[dict[str, Any]],
    pred_cache_path: Path,
    use_bf16: bool,
    max_new_tokens: int,
) -> list[dict[str, Any]]:
    cached: dict[str, dict[str, Any]] = {}
    if pred_cache_path.exists():
        for row in _load_jsonl(pred_cache_path):
            cached[row["eval_id"]] = row

    pending = [r for r in eval_rows if r["eval_id"] not in cached]
    if not pending:
        print(f"[EVAL:{arm_name}] All {len(eval_rows)} predictions loaded from cache.")
        return [cached[r["eval_id"]] for r in eval_rows]

    print(f"[EVAL:{arm_name}] Generating {len(pending)}/{len(eval_rows)} predictions...")
    model, tokenizer = _load_base_4bit(model_id, use_bf16)
    if adapter_dir is not None:
        resolved = _resolve_adapter_dir(adapter_dir)
        assert resolved is not None, f"Missing adapter in {adapter_dir}"
        model = PeftModel.from_pretrained(model, str(resolved), is_trainable=False)
    model.eval()
    model.config.use_cache = True

    pred_cache_path.parent.mkdir(parents=True, exist_ok=True)
    with pred_cache_path.open("a", encoding="utf-8") as fh:
        for idx, row in enumerate(pending, start=1):
            prompt_txt = tokenizer.apply_chat_template(
                row["messages"],
                tokenize=False,
                add_generation_prompt=True,
            )
            inputs = tokenizer(prompt_txt, return_tensors="pt").to(model.device)
            t0 = time.perf_counter()
            with torch.inference_mode():
                out = model.generate(
                    **inputs,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id,
                )
            gen_ids = out[0][inputs["input_ids"].shape[-1] :]
            response = tokenizer.decode(gen_ids, skip_special_tokens=True).strip()
            rec = {
                "eval_id": row["eval_id"],
                "arm": arm_name,
                "response": response,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            cached[row["eval_id"]] = rec
            print(f"  [{arm_name} {idx:02d}/{len(pending)}] {row['eval_id']} ({rec['latency_ms']} ms)")

    del model
    _clear_cuda()
    return [cached[r["eval_id"]] for r in eval_rows]


def run_sft(
    model_id: str,
    sft_rows: list[dict[str, Any]],
    work_dir: Path,
    use_bf16: bool,
    max_length: int,
    epochs: int,
    lora_r: int,
) -> Path:
    adapter_dir = work_dir / "sft_adapter"
    if _resolve_adapter_dir(adapter_dir) is not None:
        print(f"[SFT] Found completed adapter at {adapter_dir} — skipping.")
        return adapter_dir

    ckpt_dir = work_dir / "sft_ckpts"
    model, tokenizer = _load_base_4bit(model_id, use_bf16)
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)

    texts = [
        {"text": tokenizer.apply_chat_template(r["messages"], tokenize=False)}
        for r in sft_rows
    ]
    train_ds = Dataset.from_list(texts)

    peft_cfg = LoraConfig(
        r=lora_r,
        lora_alpha=lora_r * 2,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )

    cfg_kwargs = _filter_kwargs(
        SFTConfig,
        {
            "output_dir": str(ckpt_dir),
            "num_train_epochs": epochs,
            "per_device_train_batch_size": 1,
            "gradient_accumulation_steps": 4,
            "learning_rate": 2e-4,
            "lr_scheduler_type": "cosine",
            "warmup_ratio": 0.1,
            "optim": "paged_adamw_8bit",
            "fp16": not use_bf16,
            "bf16": use_bf16,
            "gradient_checkpointing": True,
            "logging_steps": 5,
            "save_strategy": "steps",
            "save_steps": 10,
            "save_total_limit": 2,
            "max_length": max_length,
            "max_seq_length": max_length,
            "dataset_text_field": "text",
            "packing": False,
            "report_to": "none",
            "seed": 42,
        },
    )
    trainer_kwargs = _filter_kwargs(
        SFTTrainer,
        {
            "model": model,
            "args": SFTConfig(**cfg_kwargs),
            "train_dataset": train_ds,
            "peft_config": peft_cfg,
            "processing_class": tokenizer,
            "tokenizer": tokenizer,
        },
    )
    if "processing_class" in trainer_kwargs and "tokenizer" in trainer_kwargs:
        trainer_kwargs.pop("tokenizer")

    trainer = SFTTrainer(**trainer_kwargs)
    resume_ckpt = _latest_checkpoint(ckpt_dir)
    if resume_ckpt:
        print(f"[SFT] Resuming from {resume_ckpt}")
    trainer.train(resume_from_checkpoint=resume_ckpt)

    adapter_dir.mkdir(parents=True, exist_ok=True)
    trainer.model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    print(f"[SFT] Saved adapter -> {adapter_dir}")

    del trainer, model
    _clear_cuda()
    return adapter_dir


def run_dpo(
    model_id: str,
    sft_adapter_dir: Path,
    dpo_rows: list[dict[str, Any]],
    work_dir: Path,
    use_bf16: bool,
    max_length: int,
    epochs: int,
) -> Path:
    adapter_dir = work_dir / "dpo_adapter"
    if _resolve_adapter_dir(adapter_dir) is not None:
        print(f"[DPO] Found completed adapter at {adapter_dir} — skipping.")
        return adapter_dir

    resolved_sft = _resolve_adapter_dir(sft_adapter_dir)
    assert resolved_sft is not None, f"Missing SFT adapter in {sft_adapter_dir}"

    ckpt_dir = work_dir / "dpo_ckpts"
    model, tokenizer = _load_base_4bit(model_id, use_bf16)
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = PeftModel.from_pretrained(model, str(resolved_sft), is_trainable=True, adapter_name="default")
    model.load_adapter(str(resolved_sft), adapter_name="reference")
    model.set_adapter("default")

    formatted = []
    for r in dpo_rows:
        prompt_txt = tokenizer.apply_chat_template(
            r["prompt"],
            tokenize=False,
            add_generation_prompt=True,
        )
        formatted.append(
            {
                "prompt": prompt_txt,
                "chosen": r["chosen"][0]["content"].strip() + tokenizer.eos_token,
                "rejected": r["rejected"][0]["content"].strip() + tokenizer.eos_token,
            }
        )
    train_ds = Dataset.from_list(formatted)

    cfg_kwargs = _filter_kwargs(
        DPOConfig,
        {
            "output_dir": str(ckpt_dir),
            "num_train_epochs": epochs,
            "per_device_train_batch_size": 1,
            "gradient_accumulation_steps": 4,
            "learning_rate": 5e-5,
            "beta": 0.1,
            "lr_scheduler_type": "cosine",
            "warmup_ratio": 0.1,
            "optim": "paged_adamw_8bit",
            "fp16": not use_bf16,
            "bf16": use_bf16,
            "gradient_checkpointing": True,
            "logging_steps": 5,
            "save_strategy": "steps",
            "save_steps": 10,
            "save_total_limit": 2,
            "max_length": max_length,
            "max_prompt_length": int(max_length * 0.72),
            "model_adapter_name": "default",
            "ref_adapter_name": "reference",
            "report_to": "none",
            "seed": 42,
        },
    )
    trainer_kwargs = _filter_kwargs(
        DPOTrainer,
        {
            "model": model,
            "ref_model": None,
            "args": DPOConfig(**cfg_kwargs),
            "train_dataset": train_ds,
            "processing_class": tokenizer,
            "tokenizer": tokenizer,
        },
    )
    if "processing_class" in trainer_kwargs and "tokenizer" in trainer_kwargs:
        trainer_kwargs.pop("tokenizer")

    trainer = DPOTrainer(**trainer_kwargs)
    resume_ckpt = _latest_checkpoint(ckpt_dir)
    if resume_ckpt:
        print(f"[DPO] Resuming from {resume_ckpt}")
    trainer.train(resume_from_checkpoint=resume_ckpt)

    trainer.model.set_adapter("default")
    if "reference" in getattr(trainer.model, "peft_config", {}):
        trainer.model.delete_adapter("reference")
    adapter_dir.mkdir(parents=True, exist_ok=True)
    trainer.model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    print(f"[DPO] Saved adapter -> {adapter_dir}")

    del trainer, model
    _clear_cuda()
    return adapter_dir


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-id", default="Qwen/Qwen2.5-3B-Instruct")
    parser.add_argument("--data-dir", default="datasets/phase9")
    parser.add_argument("--work-dir", default="artifacts/phase9_run")
    parser.add_argument("--out-json", default="experiments/v9_predictions.json")
    parser.add_argument("--sft-epochs", type=int, default=3)
    parser.add_argument("--dpo-epochs", type=int, default=2)
    parser.add_argument("--max-length", type=int, default=896)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--max-new-tokens", type=int, default=180)
    parser.add_argument("--local-4gb", action="store_true")
    args = parser.parse_args()

    if args.local_4gb:
        args.model_id = "Qwen/Qwen2.5-0.5B-Instruct"
        args.max_length = 512
        args.lora_r = 8

    data_dir = Path(args.data_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    use_bf16 = bool(
        torch.cuda.is_available()
        and torch.cuda.get_device_capability(0)[0] >= 8
        and torch.cuda.is_bf16_supported()
    )   
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    print(f"Device: {gpu_name} | bf16={use_bf16} | model={args.model_id} | work_dir={work_dir}")

    sft_rows = _load_jsonl(data_dir / "sft_train.jsonl")
    dpo_rows = _load_jsonl(data_dir / "dpo_train.jsonl")
    eval_rows = _load_jsonl(data_dir / "eval_holdout.jsonl")

    base_preds = _eval_arm("base", args.model_id, None, eval_rows, work_dir / "eval_base.jsonl", use_bf16, args.max_new_tokens)
    sft_dir = run_sft(args.model_id, sft_rows, work_dir, use_bf16, args.max_length, args.sft_epochs, args.lora_r)
    sft_preds = _eval_arm("sft", args.model_id, sft_dir, eval_rows, work_dir / "eval_sft.jsonl", use_bf16, args.max_new_tokens)
    dpo_dir = run_dpo(args.model_id, sft_dir, dpo_rows, work_dir, use_bf16, args.max_length, args.dpo_epochs)
    dpo_preds = _eval_arm("sft_dpo", args.model_id, dpo_dir, eval_rows, work_dir / "eval_dpo.jsonl", use_bf16, args.max_new_tokens)

    payload = {
        "model_id": args.model_id,
        "gpu": gpu_name,
        "sft_rows": len(sft_rows),
        "dpo_rows": len(dpo_rows),
        "eval_rows": len(eval_rows),
        "hyperparams": {
            "sft_epochs": args.sft_epochs,
            "dpo_epochs": args.dpo_epochs,
            "lora_r": args.lora_r,
            "max_length": args.max_length,
            "dpo_beta": 0.1,
        },
        "predictions": {
            "base": base_preds,
            "sft": sft_preds,
            "sft_dpo": dpo_preds,
        },
    }
    for dest in (work_dir / "v9_predictions.json", Path(args.out_json)):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Done! Predictions saved to {work_dir / 'v9_predictions.json'} and {args.out_json}")


if __name__ == "__main__":
    main()