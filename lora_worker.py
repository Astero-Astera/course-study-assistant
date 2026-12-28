"""Optional isolated worker. Run with Python 3.12 and requirements-lora.txt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
BASE = Path(os.getenv("STUDY_HF_BASE", ROOT / "private/qwen-base")).resolve()
ADAPTER = Path(os.getenv("STUDY_ADAPTER", ROOT / "private/course-lora")).resolve()
SYSTEM = r"你是大学课程教师。用中文依次写定义、成立条件、反例、自测。数学变量使用 \( ... \)。不编造教材出处。"


def messages(course, topic):
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"课程：{course}\n知识点：{topic}"}]


def main():
    import torch
    import peft
    import transformers
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["train", "generate", "baseline"])
    parser.add_argument("--data", type=Path, default=ROOT / "lora-demo.jsonl")
    parser.add_argument("--epochs", type=int, default=2)
    args = parser.parse_args()
    torch.manual_seed(42)
    torch.set_num_threads(min(6, os.cpu_count() or 1))
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if device == "cuda" and torch.cuda.is_bf16_supported() else torch.float32
    if args.action == "train" and (ADAPTER.exists() or not 1 <= args.epochs <= 30):
        raise ValueError("目标目录已存在或 epochs 不在 1–30；请改用新的 STUDY_ADAPTER。")
    tok = AutoTokenizer.from_pretrained(BASE, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(BASE, local_files_only=True,
                                                torch_dtype=dtype).to(device)
    if args.action == "train":
        rows = [json.loads(s) for s in args.data.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
        if not rows:
            raise ValueError("训练集为空")
        model = get_peft_model(model, LoraConfig(task_type="CAUSAL_LM", r=8, lora_alpha=16,
                               target_modules=["q_proj", "v_proj"], lora_dropout=0.05))
        opt = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=0.0002)
        model.train()
        losses = []
        for _ in range(args.epochs):
            for i in torch.randperm(len(rows)).tolist():
                row = rows[i]
                if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("course","topic","answer")):
                    raise ValueError("每条样本须包含非空的 course、topic、answer")
                prefix = tok.apply_chat_template(messages(row["course"], row["topic"]), add_generation_prompt=True)
                completion = tok.encode(row["answer"], add_special_tokens=False) + [tok.eos_token_id]
                if len(prefix) + len(completion) > 1024:
                    raise ValueError("样本超过 1024 token，请拆分")
                ids = torch.tensor([prefix + completion], device=device)
                labels = ids.clone()
                labels[:, :len(prefix)] = -100
                opt.zero_grad()
                loss = model(input_ids=ids, labels=labels, use_cache=False).loss
                if not torch.isfinite(loss):
                    raise ValueError("训练损失异常")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                losses.append(round(loss.item(), 5))
        ADAPTER.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ADAPTER.parent) as staging:
            export = Path(staging) / "adapter"
            model.save_pretrained(export, safe_serialization=True)
            manifest = dict(base="Qwen/Qwen2.5-0.5B-Instruct", base_path=str(BASE),
                            steps=len(losses), samples=len(rows), loss=losses, seed=42,
                            epochs=args.epochs, device=device, torch=torch.__version__,
                            transformers=transformers.__version__, peft=peft.__version__,
                            data_sha256=hashlib.sha256(args.data.read_bytes()).hexdigest(),
                            adapter_id=hashlib.sha256((export/"adapter_model.safetensors").read_bytes()).hexdigest()[:12])
            (export/"run.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            export.rename(ADAPTER)
        print(json.dumps(manifest))
        return
    tag = "未微调"
    if args.action == "generate":
        run = json.loads((ADAPTER/"run.json").read_text(encoding="utf-8"))
        tag = hashlib.sha256((ADAPTER/"adapter_model.safetensors").read_bytes()).hexdigest()[:12]
        if tag != run["adapter_id"] or run["steps"] < 1:
            raise ValueError("适配器与训练记录不一致")
        model = PeftModel.from_pretrained(model, ADAPTER, local_files_only=True)
    query = json.load(sys.stdin)
    ids = tok.apply_chat_template(messages(query["course"], query["topic"]), add_generation_prompt=True,
                                  return_tensors="pt").to(device)
    with torch.inference_mode():
        pred = model.eval().generate(ids, attention_mask=torch.ones_like(ids), do_sample=False,
                                     max_new_tokens=384, pad_token_id=tok.eos_token_id)
    text = tok.decode(pred[0, ids.shape[1]:], skip_special_tokens=True).strip()
    if not text:
        raise ValueError("模型未生成正文")
    print(json.dumps(dict(text=text, model=f"Qwen2.5-0.5B-Instruct · {tag} · {ids.shape[1]} / {pred.shape[1]-ids.shape[1]} token")))


if __name__ == "__main__":
    main()
