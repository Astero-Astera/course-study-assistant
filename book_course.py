"""Build an extractive reading course in source order, without inference."""
import re
from math import ceil

CHAPTER = re.compile(r"^(?:#{1,2}\s+|第[\d一二三四五六七八九十百零〇两]+[章节篇部]|chapter\s+\d+\b)", re.I)
SECTION = re.compile(r"^(?:#{3,6}\s+|\d+\.\d+(?:\.\d+)*\s+|第[\d一二三四五六七八九十百]+节)")


def outline(text, filename):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError("没有可建课的正文。")
    explicit = any(CHAPTER.match(line) and len(line) <= 80 for line in lines)
    chapter, topic, body = "导读", "", []
    units = []

    def flush():
        if not body:
            return
        block = "\n".join(body)
        body.clear()
        for i in range(0, len(block), 2400):
            part = block[i:i+2400]
            name = topic or re.split(r"[。；：！？\n]", part, maxsplit=1)[0][:32] or "阅读要点"
            units.append((chapter, name + (f"（续 {i//2400}）" if i else ""), part))

    size = 0
    for line in lines:
        section = SECTION.match(line)
        if len(line) <= 80 and (section or CHAPTER.match(line)):
            flush()
            title = line.lstrip("# ").strip()
            if section:
                topic = title
            else:
                chapter, topic = title, ""
            size = 0
        else:
            if size and (size + len(line) > 1200 or (not explicit and not topic)):
                flush()
                size = 0
            body.append(line)
            size += len(line)
    flush()
    if not units:
        raise ValueError("只识别到标题，没有可学习的正文。")
    if not explicit and len(units) > 120:
        # Recombine short lines from PDF extraction into reasonable reading units.
        merged = []
        for ch, name, body in units:
            if merged and len(merged[-1][2]) + len(body) < 1400:
                merged[-1][2] += "\n"+body
            else:
                merged.append([ch, name, body])
        units = merged
    if len(units) > 1200:
        raise ValueError("超过单次 1200 张阅读卡上限，请按分册导入；没有保存不完整课程。")
    result = []
    for i, (ch, name, body) in enumerate(units):
        if not explicit:
            ch = f"第 {1+i//max(1,ceil(len(units)/min(8,len(units))))} 章 · 分段阅读"
        source = f"{filename} · {ch} · 阅读片段 {i+1}"
        result.append((ch, name, body, [(source, body)]))
    return result
