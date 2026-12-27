"""Rebuildable course index. Run python materials.py to sync an open chapter."""
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess

PRIVATE = Path(__file__).resolve().parent / "private"
URL = "https://zh.d2l.ai/chapter_preliminaries/linear-algebra.html"
BOOK = "Zhang、Lipton、Li、Smola：《动手学深度学习》中文版，线性代数"
FOLDERS = {"线性代数": "algebra", "机器学习": "ml", "Python 程序设计": "python"}


class Chapter(HTMLParser):
    def __init__(self):
        super().__init__()
        self.main = self.in_p = False
        self.parts = []
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.main = True
        if self.main and tag == "p":
            self.in_p, self.parts = True, []

    def handle_data(self, data):
        if self.in_p:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.in_p:
            text = " ".join("".join(self.parts).split())
            if len(text) >= 16:
                self.paragraphs.append(text)
            self.in_p = False
        if tag == "main":
            self.main = self.in_p = False


def sync():
    # curl.exe uses Windows' network stack. No URL is accepted from the browser.
    data = subprocess.check_output(["curl", "-fsSL", "--max-time", "35", URL], timeout=40)
    parser = Chapter()
    parser.feed(data.decode("utf-8"))
    if not parser.paragraphs:
        raise ValueError("未找到正文段落，保留原索引")
    PRIVATE.mkdir(exist_ok=True)
    tmp = PRIVATE / "d2l.tmp"
    tmp.write_text(json.dumps(parser.paragraphs, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PRIVATE / "d2l.json")
    return len(parser.paragraphs)


def chunks(course):
    cache = PRIVATE / "d2l.json"
    if course == "线性代数" and cache.is_file():
        for i, text in enumerate(json.loads(cache.read_text(encoding="utf-8")), 1):
            yield f"{BOOK} · 段落 {i} · {URL}", text
    for path in sorted((PRIVATE / "notes" / FOLDERS[course]).glob("*.txt")):
        if path.is_symlink() or path.stat().st_size > 2_000_000:
            continue
        for i, text in enumerate(re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig")), 1):
            for offset in range(0, len(text), 800):
                yield f"本地资料 {path.name} · 段落 {i} · 字符 {offset + 1}", text[offset:offset + 800]


def terms(text):
    words = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]+", text.lower())
    return {t for word in words for t in (
        [word] if word.isascii() else [word[i:i + 2] for i in range(len(word) - 1)])}


def retrieve(course, query):
    query_terms = terms(query)
    docs = [(source, text, terms(text)) for source, text in chunks(course)]
    counts = Counter(t for _, _, tokens in docs for t in tokens)
    scored = [(sum(1 / counts[t] for t in query_terms & tokens), source, text)
              for source, text, tokens in docs if query_terms & tokens]
    return [(source, text[:1000]) for _, source, text in sorted(scored, reverse=True)[:3]]


if __name__ == "__main__":
    print(f"已同步 {sync()} 个正文段落。资料：{BOOK}\n{URL}")
