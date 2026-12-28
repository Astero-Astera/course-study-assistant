"""Two-step resource import: preview the retrieved evidence, then publish a lesson."""
from email import policy
from email.parser import BytesParser
from html import escape as h
import json
import io
import re
import subprocess
import zipfile
from xml.etree import ElementTree
from urllib.parse import parse_qs

import materials
import study
import local_tools


def book_text(filename, raw):
    if filename.lower().endswith((".pdf", ".djvu", ".djv")):
        if len(raw) > local_tools.LIMIT:
            raise ValueError("PDF / DjVu 单个文件上限为 16 MB。")
        return local_tools.document_text(".pdf" if filename.lower().endswith(".pdf") else ".djvu", raw)
    if len(raw) > 2_000_000:
        raise ValueError("单个文件上限为 2 MB。")
    if filename.lower().endswith((".txt", ".md")):
        return raw.decode("utf-8-sig")
    if not filename.lower().endswith(".docx"):
        raise ValueError("请选择 TXT、Markdown、DOCX、PDF 或 DjVu。")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 6_000_000:
                raise ValueError("Word 正文过大，请按章节拆分。")
            xml = archive.read(info)
        if b"<!DOCTYPE" in xml.upper():
            raise ValueError("不支持带自定义实体的文档。")
        root = ElementTree.fromstring(xml)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        return "\n\n".join("".join(t.text or "" for t in p.findall(".//w:t", ns))
                           for p in root.findall(".//w:p", ns))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError) as exc:
        raise ValueError("无法读取 Word 正文。请使用未加密的 DOCX 或导出为 TXT。") from exc


def form_data(env):
    length = int(env.get("CONTENT_LENGTH") or 0)
    if not 0 < length <= local_tools.LIMIT + 100_000:
        raise ValueError("上传内容过大，请按章节拆分。")
    body = env["wsgi.input"].read(length)
    content_type = env.get("CONTENT_TYPE", "")
    if not content_type.startswith("multipart/form-data"):
        return {k: v[0] for k, v in parse_qs(body.decode("ascii"), keep_blank_values=True).items()}
    msg = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + body)
    fields = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        raw = part.get_payload(decode=True) or b""
        if name == "upload" and part.get_filename():
            filename = re.split(r"[/\\]", part.get_filename())[-1]
            fields.update(filename=filename, text=book_text(filename, raw))
        elif name in {"course", "chapter", "topic", "source", "confirm", "edited"}:
            fields[name] = raw.decode("utf-8").strip()
    return fields


def form(courses):
    options = "".join(f'<option value="{h(c)}"></option>' for c in courses)
    sources = "".join(f'<option value="{k}">{h(title)}</option>'
                      for k, (title, _) in materials.SOURCES.items())
    return f"""<article><small>资料 → 证据 → 知识点</small><h2>从资料创建学习内容</h2>
<p>选择已有课程名称即可补充内容；输入新名称即可建课。RAG 先核对原文，LoRA 则先预览训练后模型生成的课程卡。</p>
<form method="post" enctype="multipart/form-data">
<label>课程名称<input name="course" list="courses" maxlength="60" required placeholder="已有课程或新课程"></label>
<datalist id="courses">{options}</datalist>
<label>章节<input name="chapter" maxlength="80" required placeholder="例如：第二章 向量"></label>
<label>知识点 / 检索词<input name="topic" maxlength="120" required placeholder="例如：点积"></label>
<label>建课方式与资料<select name="source" onchange="this.form.upload.disabled=this.value!=='local'"><option value="local">RAG · 本地文件</option>{sources}
<option value="lora">LoRA · 已微调的课程模型（无需文件）</option></select></label>
<label>本地课本或笔记<input type="file" name="upload" accept=".txt,.md,.docx,.pdf,.djvu,.djv"></label>
<small>TXT、Markdown、DOCX 上限 2 MB；PDF、DjVu 上限 16 MB，须有文本层。在线章节来自《动手学深度学习》。仅使用授权资料。
<br>LoRA 路径根据课程名和知识点生成，不读取附件、不做检索，不代表有教材原文支持。</small>
<p><button>准备预览</button></p></form></article>"""


def service(env, params, courses):
    if env["REQUEST_METHOD"] == "GET" and "draft" not in params:
        return "200 OK", form(courses), None
    if env["REQUEST_METHOD"] == "POST" and "draft" not in params:
        fields = form_data(env)
        course, chapter, topic = (fields.get(k, "").strip() for k in ("course", "chapter", "topic"))
        if not (0 < len(course) <= 60 and 0 < len(chapter) <= 80 and 0 < len(topic) <= 120):
            raise ValueError("请填写课程、章节和知识点名称。")
        key = fields.get("source", "")
        if key == "lora":
            if fields.get("filename"):
                raise ValueError("微调建课不需要附件，请移除文件或使用 RAG。")
            try:
                summary, model = local_tools.generate_lora(course, topic)
            except ValueError as exc:
                return "503 Service Unavailable", f"<article>{h(str(exc))}</article>", None
            number = study.lora_draft(course, chapter, topic, summary, model)
            return "303 See Other", "", f"/library?draft={number}"
        if key == "local":
            if not fields.get("filename"):
                raise ValueError("请先选择本地课本文件。")
            name = fields["filename"]
            paragraphs = re.split(r"\n\s*\n", fields["text"])
        elif key in materials.SOURCES:
            title, url = materials.SOURCES[key]
            name = f"《动手学深度学习》· {title} · {url}"
            try:
                paragraphs = materials.fetch(url)
            except (OSError, ValueError, subprocess.SubprocessError):
                return "503 Service Unavailable", "<article>网络资料暂时不可读。可稍后重试，或改用本地授权文本。</article>", None
        else:
            raise ValueError("资料源不在目录中。")
        passages = ((f"{name} · 段 {n} · 字符 {j + 1}", p[j:j + 800])
                    for n, p in enumerate(paragraphs, 1) for j in range(0, len(p), 800))
        evidence = materials.rank(passages, topic)
        if not evidence:
            return "200 OK", "<article><h2>没有命中资料</h2>未创建课程。请换用原文中的术语再试。</article>", None
        number = study.draft(course, chapter, topic, evidence)
        return "303 See Other", "", f"/library?draft={number}"
    number = int(params["draft"][0])
    row = study.lesson(number)
    if not row:
        raise ValueError("预览记录不存在。")
    evidence = json.loads(row["evidence"])
    if row["summary"] is not None:
        return "303 See Other", "", f"/?q={1000+number}&mode=review"
    tuned = study.preview(number)
    if tuned and env["REQUEST_METHOD"] == "GET":
        return "200 OK", (f'<article><small>{h(row["course"])} / {h(row["chapter"])} · {h(tuned["model"])}</small>'
                          f'<h2>{h(row["topic"])}</h2><p>生成草稿，无检索来源；请核对概念与例子。</p>'
                          f'<div class="text">{h(tuned["summary"])}</div><form method="post">'
                          f'<label>核验后的课程正文（可修改）<textarea name="edited" rows="9" maxlength="8000" required style="width:100%">{h(tuned["summary"])}</textarea></label>'
                          '<button name="confirm" value="yes">确认并加入课程</button></form></article>'), None
    if env["REQUEST_METHOD"] == "POST":
        fields = form_data(env)
        if fields.get("confirm") != "yes":
            raise ValueError("请先确认资料。")
        if tuned:
            final = fields.get("edited", tuned["summary"]).replace("\r\n", "\n").strip()
            if not 0 < len(final) <= 8000:
                raise ValueError("课程正文不能为空或超过 8000 字。")
            study.publish(number, final, tuned["model"] + (" · 人工修订" if final != tuned["summary"] else ""))
            return "303 See Other", "", f"/?q={1000+number}&mode=review"
        try:
            summary, model = study.generate(row["course"], "围绕“"+row["topic"]+"”讲解定义、要点和一个例子", evidence)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return "503 Service Unavailable", f'<article>模型未返回可用内容，预览已保留。<a href="/library?draft={number}">返回重试</a></article>', None
        study.publish(number, summary, model)
        return "303 See Other", "", f"/?q={1000+number}&mode=review"
    entries = "".join(f'<li><b>[{i}] {h(s)}</b><p class="text">{h(t)}</p></li>'
                      for i, (s, t) in enumerate(evidence, 1))
    return "200 OK", (f'<article><small>{h(row["course"])} / {h(row["chapter"])}</small>'
                       f'<h2>{h(row["topic"])}</h2><p>检索命中 {len(evidence)} 段。核对依据后再发布。</p>'
                       f'<ol>{entries}</ol><form method="post"><button name="confirm" value="yes">根据原文生成并加入课程</button></form></article>'), None
