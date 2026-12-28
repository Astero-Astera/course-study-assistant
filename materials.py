"""Rebuildable course index. Run python materials.py to sync an open chapter."""
from collections import Counter
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import getproxies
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
        if tag == "main" or dict(attrs).get("role") == "main":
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
    env = os.environ.copy()
    proxy = getproxies().get("https")
    if proxy:
        env.setdefault("HTTPS_PROXY", proxy)
    return subprocess.check_output(["curl", "-fsS", "--max-time", "15", "--max-filesize", "5000000", url], env=env, timeout=18).decode("utf-8")


class Directory(HTMLParser):
    """Collect only chapter links on the known textbook host."""
    def __init__(self, python=False):
        super().__init__()
        self.python = python
        self.links, self.path, self.label = {}, "", []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            path = dict(attrs).get("href", "").removeprefix("./")
            pattern = r"[\w-]+\.html(?:#[\w-]+)?" if self.python else r"chapter_[\w-]+/[\w-]+\.html"
            self.path = path if re.fullmatch(pattern, path) else ""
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


def online_pages(keyword, source="online", limit=3):
    """Yield one (book, chapter, URL, paragraphs) tuple per matched page."""
    if source not in {"online","wikibooks","pydocs"}:
        raise ValueError("未知开放资料源")
    if source == "wikibooks":
        api = "https://zh.wikibooks.org/w/api.php?"
        def pages(**params):
            result = json.loads(read_web(api+urlencode(dict(action="query",format="json",formatversion=2,**params))))
            if "error" in result or "warnings" in result:
                raise ValueError("维基教科书未能按请求返回教材，请稍后重试。")
            return result.get("query", {}).get("pages", [])

        hits = sorted(pages(generator="search", gsrsearch=keyword, gsrlimit=limit*5,
                            gsrnamespace=0), key=lambda p: p.get("index", 0))
        def priority(p):
            title = p["title"].casefold()
            key = keyword.strip().casefold()
            return (title != key, not title.startswith(key+"/"))
        ordered = sorted(hits, key=priority)
        # Visit different books before filling spare slots with sibling pages.
        seen, first, siblings = set(), [], []
        for hit in ordered:
            root = hit["title"].split("/", 1)[0]
            (siblings if root in seen else first).append(hit)
            seen.add(root)
        count = 0
        for hit in (first + siblings)[:limit*2]:
            page = next(iter(pages(pageids=int(hit["pageid"]), prop="extracts", explaintext=1)), {})
            text = page.get("extract","")
            if text.strip():
                url = f"https://zh.wikibooks.org/?curid={int(hit['pageid'])}"
                yield "维基教科书", hit["title"], url, text.splitlines()
                count += 1
                if count == limit:
                    break
        return
    python = source == "pydocs"
    root = "https://docs.python.org/zh-cn/3/tutorial/" if python else "https://zh.d2l.ai/"
    book = "Python 官方教程" if python else "动手学深度学习"
    parser = Directory(python)
    parser.feed(read_web(root+("index.html" if python else "")))
    if not parser.links:
        raise ValueError("教材目录不可读")
    def score(item):
        path, title = item
        return (keyword.casefold() in title.casefold(), len(terms(keyword) & terms(title+" "+path)))
    matches = sorted(parser.links.items(), key=score, reverse=True)
    seen = set()
    for path, title in matches:
        if not any(score((path, title))) and keyword.casefold() not in book.casefold():
            break
        url = root + path.split("#")[0]
        if url in seen or path.split("#")[0].endswith("index.html"):
            continue
        seen.add(url)
        yield book, parser.links.get(path.split("#")[0], title), url, fetch(url)
        if len(seen) == limit:
            break


def online_evidence(keyword, topic, source="online"):
    passages = []
    for book, title, url, paragraphs in online_pages(keyword, source):
        for i, text in enumerate(paragraphs, 1):
            for j in range(0, len(text), 800):
                passages.append((f"《{book}》· {title} · {url} · 段 {i} · 字符 {j+1}", text[j:j+800]))
    return rank(passages, topic)


def online_course(keyword, source):
    import book_course
    units = []
    for book, title, url, paragraphs in online_pages(keyword, source, limit=6):
        content = "\n".join(p for p in paragraphs if p.strip())
        if not content:
            continue
        if source == "wikibooks":
            content = re.sub(r"^(={2,6})[ \t]*(.*?)[ \t]*\1[ \t]*$",
                             lambda m: "#"*len(m[1])+" "+m[2], content, flags=re.M)
        for i, (ch, topic, text, _) in enumerate(book_course.outline("## 正文\n"+content, title), 1):
            chapter = f"{title} · {ch}" if source == "wikibooks" and ch != "正文" else title
            units.append((chapter,topic,text,[(f"{book} · {title} · {url} · 阅读片段 {i}",text)]))
        if len(units) > 1200:
            raise ValueError("本次课程太大，请缩小检索主题。")
    return units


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
