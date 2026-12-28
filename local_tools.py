"""Bounded local document conversion and isolated LoRA inference."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
LIMIT = 16_000_000


def document_text(ext, raw):
    pdf = ext == ".pdf"
    if not (b"%PDF-" in raw[:1024] if pdf else raw.startswith(b"AT&TFORM")):
        raise ValueError("文件内容与 PDF / DjVu 扩展名不符。")
    tool = "pdftotext" if pdf else "djvutxt"
    program = os.getenv("STUDY_" + tool.upper()) or shutil.which(tool)
    if not program and not pdf:
        portable = ROOT / "private/djvu-tools/ucrt64/bin/djvutxt.exe"
        program = str(portable) if portable.is_file() else None
    if not program:
        raise ValueError(f"缺少 {tool}。请按 README 安装文本提取工具。")
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp)/("book"+ext), Path(tmp)/"text.txt"
        source.write_bytes(raw)
        try:
            subprocess.run([program, *(["-enc", "UTF-8"] if pdf else []), str(source), str(target)],
                           cwd=tmp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=40, check=True)
            if target.stat().st_size > 4_000_000:
                raise ValueError("提取的正文超过 4 MB，请按章节拆分。")
            text = target.read_text(encoding="utf-8-sig").replace("\f", "\n\n").strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(f"{tool} 未能提取正文，请检查转换器、文件完整性及加密状态。") from exc
    if not text:
        raise ValueError("文件没有可用文本层；请先 OCR 或选择带文字层的课本。")
    return text


def generate_lora(course, topic):
    worker = ROOT / "lora_worker.py"
    default = ROOT / ("private/lora-env/Scripts/python.exe" if os.name == "nt" else "private/lora-env/bin/python")
    python = Path(os.getenv("STUDY_LORA_PYTHON", default))
    adapter = Path(os.getenv("STUDY_ADAPTER", ROOT / "private/course-lora"))
    if not python.is_file() or not (adapter/"adapter_model.safetensors").is_file():
        raise ValueError("微调环境或适配器未就绪。请先按《微调与文档导入》完成离线训练；未调用基准模型。")
    try:
        run = subprocess.run([str(python), "-B", "-X", "utf8", str(worker), "generate"],
                             cwd=ROOT, input=json.dumps(dict(course=course, topic=topic)),
                             capture_output=True, text=True, encoding="utf-8", timeout=240, check=True)
        result = json.loads(run.stdout)
        return result["text"], "LoRA · " + result["model"]
    except (OSError, subprocess.SubprocessError, KeyError, ValueError) as exc:
        raise ValueError("LoRA 推理失败。请检查基座、适配器、可用内存或运行命令行诊断；未回退到 RAG。") from exc
