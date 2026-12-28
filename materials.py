"""Rebuildable course index. Run python materials.py to sync an open chapter."""
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import study

PRIVATE = Path(__file__).resolve().parent / "private"
URL = "https://zh.d2l.ai/chapter_preliminaries/linear-algebra.html"
BOOK = "Zhang、Lipton、Li、Smola：《动手学深度学习》中文版，线性代数"
FOLDERS = {"线性代数": "algebra", "机器学习": "ml", "Python 程序设计": "python"}
SOURCES = {
    "algebra": ("线性代数：标量、向量与矩阵", URL),
    "calculus": ("微积分：导数与梯度", URL.replace("linear-algebra", "calculus")),
    "probability": ("概率与统计：随机变量", URL.replace("linear-algebra", "probability")),
}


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


def read_web(url):
    return subprocess.check_output(["curl", "-fsS", "--max-time", "15", "--max-filesize", "5000000", url], timeout=18).decode("utf-8")


class Directory(HTMLParser):
    """Collect only chapter links on the known textbook host."""
    def __init__(self):
        super().__init__()
        self.links, self.path, self.label = {}, "", []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            path = dict(attrs).get("href", "").removeprefix("./")
            self.path = path if re.fullmatch(r"chapter_[\w-]+/[\w-]+\.html", path) else ""
            self.label = []

    def handle_data(self, data):
        if self.path:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.path:
            title = " ".join("".join(self.label).split())
            if title:
                self.links.setdefault(self.path, title)
            self.path = ""


def online_evidence(keyword, topic):
    root = "https://zh.d2l.ai/"
    parser = Directory()
    parser.feed(read_web(root))
    if not parser.links:
        raise ValueError("教材目录不可读")
    def score(item):
        path, title = item
        return (keyword.casefold() in title.casefold(), len(terms(keyword) & terms(title+" "+path)))
    matches = sorted(parser.links.items(), key=score, reverse=True)
    passages = []
    for path, title in matches[:3]:
        if not any(score((path, title))):
            break
        url = root + path
        for i, text in enumerate(fetch(url), 1):
            for j in range(0, len(text), 800):
                passages.append((f"《动手学深度学习》· {title} · {url} · 段 {i} · 字符 {j+1}", text[j:j+800]))
    return rank(passages, topic)


def fetch(url):
    parser = Chapter()
    parser.feed(read_web(url))
    if not parser.paragraphs:
        raise ValueError("未找到正文段落，保留原索引")
    return parser.paragraphs


def sync():
    paragraphs = fetch(URL)
    PRIVATE.mkdir(exist_ok=True)
    tmp = PRIVATE / "d2l.tmp"
    tmp.write_text(json.dumps(paragraphs, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PRIVATE / "d2l.json")
    return len(paragraphs)


def chunks(course):
    for row in study.lessons():
        if row["course"] == course:
            yield from json.loads(row["evidence"])
    cache = PRIVATE / "d2l.json"
    if course == "线性代数" and cache.is_file():
        for i, text in enumerate(json.loads(cache.read_text(encoding="utf-8")), 1):
            yield f"{BOOK} · 段落 {i} · {URL}", text
    if course not in FOLDERS:
        return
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


def rank(passages, query):
    query_terms = terms(query)
    docs = [(source, text, terms(text)) for source, text in dict.fromkeys(map(tuple, passages))]
    counts = Counter(t for _, _, tokens in docs for t in tokens)
    scored = [(sum(1 / counts[t] for t in query_terms & tokens), source, text)
              for source, text, tokens in docs if query_terms & tokens]
    # Equal scores retain the source's reading order, not the label's lexical order.
    return [(source, text[:1000]) for _, source, text in sorted(scored, key=lambda r: -r[0])[:3]]


def retrieve(course, query):
    return rank(chunks(course), query)


if __name__ == "__main__":
    print(f"已同步 {sync()} 个正文段落。资料：{BOOK}\n{URL}")
