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
import book_course
from model_ui import info, chooser, GUIDE


def book_text(filename, raw):
    if filename.lower().endswith((".pdf", ".djvu", ".djv")):
        if len(raw) > local_tools.LIMIT:
            raise ValueError("PDF / DjVu 单个文件上限为 32 MB。")
        return local_tools.document_text(".pdf" if filename.lower().endswith(".pdf") else ".djvu", raw)
    if len(raw) > 4_000_000:
        raise ValueError("TXT、Markdown、DOCX 单个文件上限为 4 MB。")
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
        elif name in {"course", "course_kind", "existing", "chapter", "topic", "source", "keyword", "confirm", "edited", "action"}:
            fields[name] = raw.decode("utf-8").strip()
    return fields


def form(courses, protected=()):
    options = "".join(f'<option>{h(c)}</option>' for c in courses)
    removable = "".join(f'<option>{h(c)}</option>' for c in courses if c not in protected)
    removal = (f'<form method="post"><label>要删除的自建课程<select name="target" required><option value="">请选择</option>{removable}</select></label>'
               '<label>再次输入完整课程名确认<input name="repeat" required autocomplete="off"></label>'
               '<button name="action" value="delete">永久删除所选课程内容</button></form>' if removable else '<p>暂无已发布的自建课程可删除。</p>')
    sources = "".join(f'<option value="{k}">{h(title)}</option>'
                      for k, (title, _) in materials.SOURCES.items())
    rows = study.lessons()
    items = "".join(f'<option value="{r["id"]}">{h(r["course"])} / {h(r["chapter"])} / {h(r["topic"])}</option>' for r in rows)
    granular = (f'<form method="post"><label>定位知识点<select name="unit" required><option value="">请选择</option>{items}</select></label>'
                '<label>删除范围<select name="scope"><option value="topic">仅所选知识点</option><option value="chapter">所选章节的全部自建内容</option></select></label>'
                '<label>输入对应知识点名或章节名以确认<input name="repeat" required></label>'
                '<button name="action" value="remove-unit">确认删除</button></form>') if rows else '暂无自建知识点。'
    return f"""<article><small>资料 → 证据 → 知识点</small><h2>从资料创建学习内容</h2>
<p>选择已有课程名称即可补充内容；输入新名称即可建课。RAG 先核对原文，LoRA 则先预览训练后模型生成的课程卡。</p>
<form method="post" enctype="multipart/form-data">
<label>课程操作<select name="course_kind" onchange="toggleFields(this.form)"><option value="existing">补充已有课程</option><option value="new">建立新课程</option></select></label>
<label id="existing-course">已有课程<select name="existing" required><option value="">请选择课程</option>{options}</select></label>
<label id="new-course" hidden>新课程名称<input name="course" maxlength="60" disabled placeholder="例如：数学分析"></label>
<label>章节名称 {info("章节是课程目录中的分组，如第二章 向量。同一章节下可有多个知识点。")}<input name="chapter" maxlength="80" required placeholder="例如：第二章 向量"></label>
<label>知识点 / 检索词 {info("知识点是一张学习卡的主题。RAG 用这个名称在正文中找证据；优先填写教材原词。")}<input name="topic" maxlength="120" required placeholder="例如：点积"></label>
<label>建课方式与资料 {info("RAG 先检索原文，再调用模型；LoRA 使用已微调的本地适配器，不查教材。")}<select name="source" onchange="toggleFields(this.form)"><option value="local">RAG · 本地文件</option>
<optgroup label="在线搜索开放资源"><option value="online">动手学深度学习 · 目录搜索</option><option value="pydocs">Python 官方教程 · 目录搜索</option><option value="wikibooks">中文维基教科书 · 跨学科全文搜索</option></optgroup><optgroup label="指定教材章节：《动手学深度学习》">{sources}</optgroup>
<option value="lora">LoRA · 已微调的课程模型（无需文件）</option></select></label>
<div id="local-book"><label>本地课本或笔记<input type="file" name="upload" required accept=".txt,.md,.docx,.pdf,.djvu,.djv"></label>
<button type="button" onclick="this.form.upload.click()">重新选取资料</button> <small>只替换文件，保留上面填写的内容。</small></div>
<label id="web-key" hidden>在线搜索关键词 {info("先用宽一些的词定位候选页面，再按上方知识点筛选相关原文。")}<input name="keyword" maxlength="80" disabled placeholder="例如：线性回归、列表、经济学"><small>检索所选来源的最多三个页面，再按知识点筛选。</small></label>
<small>TXT、Markdown、DOCX 上限 4 MB；PDF、DjVu 上限 32 MB，须有文本层。在线章节来自《动手学深度学习》。仅使用授权资料。
<br>LoRA 路径根据课程名和知识点生成，不读取附件、不做检索，不代表有教材原文支持。</small>
<p><button>准备预览</button></p></form></article>
<details><summary>删除一门自建课程</summary><p>移除该课程所有知识点、原文片段和草稿，不可撤销。学习历史保留；内置示例课程受保护。</p>{removal}</details>
<details><summary>删除知识点或章节 {info("仅移除数据库中生成的内容，内置示例及学习历史不变。此操作不可撤销。")}</summary>{granular}</details>
<style>[hidden]{{display:none!important}}</style>
<script>function toggleFields(f) {{
 for(const [id,key,on] of [['existing-course','existing',f.course_kind.value==='existing'],['new-course','course',f.course_kind.value==='new'],['web-key','keyword',['online','pydocs','wikibooks'].includes(f.source.value)],['local-book','upload',f.source.value==='local']]) {{
 document.getElementById(id).hidden=!on; f.elements[key].disabled=!on; f.elements[key].required=on;
 }} }}</script>"""


def tabs(params):
    active = "web" if "web" in params else "whole" if "whole" in params else "single"
    links = []
    for key, url, label in (("single","/library","生成单个知识点"),("whole","/library?whole=1","本地整书建课"),("web","/library?web=1","网络整课建课")):
        current = ' aria-current="page"' if key == active else ""
        links.append(f'<a href="{url}"{current}>{label}</a>')
    return '<nav aria-label="建课范围">' + "".join(links) + '</nav>'


def web_form(courses):
    options = "".join(f'<option>{h(c)}</option>' for c in courses)
    return f"""<article><h2>网络整课建课</h2><p>按主题读取最多六个匹配页面。维基教科书按页面和正文标题分章，其他来源按页面分章。每个知识点附一道问答练习并保留网址，无需大模型。</p>
<form method="post" action="/library?web=1">
<label>课程目标<select name="course_kind" onchange="const f=this.form,n=this.value==='new'; for(const [e,v] of [[f.course,n],[f.existing,!n]]){{e.disabled=!v;e.required=v;e.parentElement.hidden=!v}}">
<option value="new">创建新课程</option><option value="existing">补充已有课程</option></select></label>
<label>新课程名<input name="course" maxlength="60" required></label>
<label hidden>已有课程<select name="existing" disabled><option value="">请选择</option>{options}</select></label>
<label>检索主题<input name="keyword" required maxlength="80" placeholder="例如：Python、线性回归、经济学"></label>
<label>开放资源<select name="source"><option value="pydocs">Python 官方中文教程</option><option value="online">动手学深度学习</option><option value="wikibooks">中文维基教科书</option></select></label>
<small>补充时保留已有章节和历史，跳过正文完全相同的阅读卡。课程覆盖范围取决于检索结果，不等同于完整教学大纲。</small>
<p><button name="action" value="web-course">检索并加入课程</button></p></form></article>"""


def service(env, params, courses, protected=()):
    status, panel, location = _service(env, params, courses, protected)
    return status, tabs(params) + panel if not location else panel, location


def _service(env, params, courses, protected=()):
    if env["REQUEST_METHOD"] == "GET" and "draft" not in params:
        notice = "<p role='status'>课程内容已删除，学习历史已保留。</p>" if "deleted" in params else ""
        whole = f"""<article><h2>整本书生成课程 {info("识别章节和小节标题，保留原文。无标题时按正文顺序划分阅读单元；不调用模型。")}</h2>
<form method="post" enctype="multipart/form-data"><label>新课程名称<input name="course" maxlength="60" required></label>
<label>本地授权课本<input type="file" name="upload" accept=".txt,.md,.docx,.pdf,.djvu,.djv" required></label>
<p>一次导入完整可提取正文并发布。章节与知识点自动划分，不生成未核验的习题；同名课程不会被覆盖。</p>
<button name="action" value="book">一键分章并建立课程</button></form></article>"""
        return "200 OK", GUIDE + notice + (web_form(courses) if "web" in params else whole if "whole" in params else form(courses, protected)), None
    if env["REQUEST_METHOD"] == "POST" and "draft" not in params:
        fields = form_data(env)
        if fields.get("action") == "web-course":
            kind = fields.get("course_kind")
            append = kind == "existing"
            course = fields.get("existing" if append else "course","").strip()
            keyword, source = fields.get("keyword","").strip(), fields.get("source","")
            if kind not in {"existing","new"} or not 0 < len(course) <= 60 or (course in courses) != append:
                raise ValueError("请选有效的已有课程，或使用未占用的新课程名。")
            if not 0 < len(keyword) <= 80 or source not in {"online","wikibooks","pydocs"}:
                raise ValueError("请填写检索主题，并选择支持的开放资料来源。")
            try:
                units = materials.online_course(keyword, source)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                return "503 Service Unavailable", "<article>资料读取未完成，本次没有写入。请更换主题或来源后重试。</article>"+web_form(courses), None
            if not units:
                return "200 OK", "<p role='status'>没有匹配的页面；未创建或修改课程。</p>"+web_form(courses), None
            first = study.save_book(course,units,append=append,online=True)
            if not first:
                return "200 OK", "<p role='status'>检索内容已在该课程中，没有重复添加。</p>"+web_form(courses), None
            return "303 See Other","",f"/?q={1000+first}&mode=review"
        if fields.get("action") == "book":
            course = fields.get("course","").strip()
            if not 0 < len(course) <= 60 or course in courses or not fields.get("filename"):
                raise ValueError("请提供未使用的课程名和本地教材文件。")
            units = book_course.outline(fields.get("text",""),fields["filename"])
            first = study.save_book(course, units)
            return "303 See Other", "", f"/?q={1000+first}&mode=review"
        if fields.get("action") == "remove-unit":
            row = study.lesson(int(fields.get("unit","0")))
            scope = fields.get("scope")
            if not row or row["summary"] is None or scope not in ("topic","chapter") or row[scope] != fields.get("repeat","").strip():
                raise ValueError("未删除。请选择有效范围并输入对应的完整名称。")
            study.remove_course(row["course"], row["chapter"], row["id"] if scope == "topic" else None)
            return "303 See Other", "", "/library?deleted=1"
        if fields.get("action") == "delete":
            target = fields.get("target", "")
            if not target or target not in courses or target in protected or target != fields.get("repeat", "").strip():
                raise ValueError("未删除：请选择自建课程并输入完全相同的课程名。")
            study.remove_course(target)
            return "303 See Other", "", "/library?deleted=1"
        course, chapter, topic = (fields.get(k, "").strip() for k in ("course", "chapter", "topic"))
        kind = fields.get("course_kind")
        if kind == "existing":
            course = fields.get("existing", "")
            if course not in courses:
                raise ValueError("所选课程不存在，请刷新课程目录。")
        elif kind == "new" and course in courses:
            raise ValueError("该课程名已存在，请选择「补充已有课程」。")
        elif kind not in {None, "new"}:
            raise ValueError("未知课程操作。")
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
        if key in {"online","pydocs","wikibooks"}:
            keyword = fields.get("keyword", "").strip()
            if not 0 < len(keyword) <= 80:
                raise ValueError("请填写在线目录关键词。")
            try:
                evidence = materials.online_evidence(keyword, topic, key)
            except (OSError, ValueError, subprocess.SubprocessError):
                return "503 Service Unavailable", "<article>在线教材暂时不可读；未建课。请稍后重试或使用本地资料。</article>", None
            if not evidence:
                return "200 OK", "<article>没有命中在线资料，未建课。请调整目录关键词或知识点名称。</article>", None
            return "303 See Other", "", f"/library?draft={study.draft(course, chapter, topic, evidence)}"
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
            summary, model = study.generate(row["course"], "围绕“"+row["topic"]+"”讲解定义、要点和一个例子", evidence, fields.get("provider","local"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return "503 Service Unavailable", f'<article>模型未返回可用内容，预览已保留。<a href="/library?draft={number}">返回重试</a></article>', None
        study.publish(number, summary, model)
        return "303 See Other", "", f"/?q={1000+number}&mode=review"
    entries = "".join(f'<li><b>[{i}] {h(s)}</b><p class="text">{h(t)}</p></li>'
                      for i, (s, t) in enumerate(evidence, 1))
    return "200 OK", (f'<article><small>{h(row["course"])} / {h(row["chapter"])}</small>'
                       f'<h2>{h(row["topic"])}</h2><p>检索命中 {len(evidence)} 段。核对依据后再发布。</p>'
                       f'<ol>{entries}</ol><form method="post">{chooser()}<button name="confirm" value="yes">根据原文生成并加入课程</button></form></article>'), None
