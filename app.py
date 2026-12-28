"""Local, dependency-free practice module. Run with: python app.py"""

from html import escape
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
import json
import os
from wsgiref.simple_server import make_server
import sqlite3
import study
from materials import retrieve
import library_ui
from model_ui import GUIDE, chooser, info


# AI-authored teaching examples, not a held-out evaluation set.
CARDS = (
    ("线性代数", "秩与解的唯一性", r"对实矩阵 \(A\in\mathbb{R}^{m\times n}\)，已知 \(Ax=b\) 有解。什么条件保证解唯一？",
     (r"\(\operatorname{rank}(A)=m\)", r"\(\operatorname{rank}(A)=n\)", r"\(b\ne 0\)"), 1,
     r"任意两解之差属于 \(A\) 的零空间。有解时，唯一性等价于 \(\ker(A)=\{0\}\)，即矩阵满列秩。",
     r"取 \(A=\begin{bmatrix}1&0\end{bmatrix}\)、\(b=1\)：矩阵满行秩，但第二个未知数仍可任取。"),
    ("机器学习", "验证集与数据泄漏", "做五折交叉验证时，标准化所用的均值和方差应从哪里估计？",
     ("全部样本", "每折的验证部分", "每折的训练部分"), 2,
     "每折只用训练部分拟合变换，然后用同一变换处理该折验证部分。",
     "即使没有使用标签，全体样本的均值也包含了验证集的分布信息。"),
    ("Python 程序设计", "可变对象与绑定", "执行 a=[1]; b=a; b.append(2) 后，a 的值是什么？",
     ("[1, 2]", "[1]", "[2]"), 0,
     "赋值让两个名称指向同一个列表；append 修改列表本身，而不是创建新列表。",
     "改成 b=a.copy() 再追加，此时修改的是另一个列表。"),
    ("线性代数", "点积与正交", r"两个非零实向量 \(u,v\) 正交时，哪个关系成立？",
     (r"\(u^\top v=0\)", r"\(u=v\)", r"\(\|u\|=\|v\|\)"), 0,
     r"实向量正交等价于 \(u^\top v=\sum_i u_i v_i=0\)。", r"例如 \((1,0)\) 与 \((0,2)\) 正交，但长度不同。"),
    ("机器学习", "留出测试集", "模型选择结束后，用哪部分数据估计泛化表现？",
     ("训练集", "未参与选择的测试集", "反复调参用的验证集"), 1,
     "测试集不参与模型选择，才能提供独立的评估。", "反复查看测试集并据此改模型，相当于把它变成验证集。"),
    ("Python 程序设计", "浅拷贝", "列表中包含另一个列表。浅拷贝外层后，哪个说法正确？",
     ("内层也被复制", "内层仍被共享", "两个外层是同一对象"), 1,
     "浅拷贝创建新的外层容器，但保留对元素的引用。", "向共享的内层列表追加元素，在两个外层中都可见。"),
)
CHAPTERS = ("线性方程组", "模型评估", "对象与引用", "向量与内积", "模型评估", "对象与引用")


def catalog():
    data = {i: (CHAPTERS[i], card) for i, card in enumerate(CARDS)}
    for row in study.lessons():
        refs = "\n".join(f"[{i}] {s}\n{t}" for i, (s, t) in enumerate(json.loads(row["evidence"]), 1))
        prompt = row["prompt"] or study.practice_prompt(row["chapter"], row["topic"], row["summary"])
        data[1000 + row["id"]] = (row["chapter"], (row["course"], row["topic"], prompt, (), None,
                                  row["summary"], row["model"] + ("\n检索依据：\n"+refs if refs else "\n微调生成，未检索教材；请独立核验。")))
    return data


MODES = {"quiz": "题目自测", "practice": "问答练习", "review": "知识点复习", "model": "模型复习卡", "rag": "教材问答"}


def supports(mode, card):
    return not ((mode == "quiz" and not card[3]) or (mode == "practice" and card[3]))


def history_page(params):
    course, mode = (params.get(k, [""])[0] for k in ("course", "mode"))
    groups = study.groups()
    def select(key, values, current):
        return f'<select name="{key}"><option value="">全部</option>' + "".join(
            f'<option {"selected" if current == v else ""}>{escape(v)}</option>' for v in sorted(set(values))) + '</select>'
    filters = ('<form class="actions"><label>课程'+select("course", (r["course"] for r in groups), course)
               +'</label><label>学习方式'+select("mode", MODES.values(), mode)+'</label><button>筛选记录</button></form>')
    items = ""
    for r in groups:
        if (course and r["course"] != course) or (mode and r["mode"] != mode):
            continue
        rows = study.recent(r["course"], r["mode"])
        content = "".join(f'<li><small>{escape(row["stamp"])}</small>'
                    f'<h3>{escape(row["topic"])}</h3><p>{escape(row["answer"])}</p>'
                    f'<div class="text">{escape(row["feedback"])}</div></li>' for row in rows)
        items += (f'<details><summary>{escape(r["course"])} / {escape(r["mode"])} · {r["n"]} 条</summary>'
                  f'<ol>{content}</ol></details>')
    return layout("学习历史", '<p>按课程与方式归档。展开查看每组最近 30 条，跳过不计入完成记录。</p>'
                  + filters + (items or "<article>当前筛选下没有记录。</article>"))


def layout(title, content, active=None):
    active = active or {"资料建课":"/library","学习历史":"/history"}.get(title,"/")
    links = []
    for url, label in (("/","学习台"),("/library","资料建课"),("/history","学习历史")):
        current = ' aria-current="page"' if active == url else ""
        links.append(f'<a href="{url}"{current}>{label}</a>')
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} · 课程学习助手</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f2f4ed;color:#18352f;font:17px/1.65 system-ui,sans-serif}}
main{{max-width:850px;margin:3vh auto;padding:20px}}header{{background:#163f35;color:#fff;padding:26px;border-radius:16px}}h1,h2,h3{{line-height:1.3}}
nav,form.actions{{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}}a{{color:#185949}}nav a{{padding:6px 12px;border:1px solid #9ab2a6;border-radius:8px;text-decoration:none}}
nav a[aria-current=true],button{{background:#195745;color:#fff}}article,section,li{{background:white;margin:13px 0;padding:20px;border-radius:12px;border:1px solid #c7d4ca}}
label{{display:block;padding:9px;margin:6px 0;background:#eff5f0;border-radius:6px;cursor:pointer}}button{{font:inherit;padding:8px 18px;border:0;border-radius:8px;cursor:pointer}}
fieldset{{border:0;padding:0}}legend{{font-weight:bold}}.text{{white-space:pre-wrap;overflow-wrap:anywhere}}small{{font-size:.86em}}ol{{padding:0;list-style:none}}</style>
<script>window.MathJax={{tex:{{inlineMath:[['\\\\(','\\\\)'],['$','$']],displayMath:[['\\\\[','\\\\]'],['$$','$$']],packages:['base','ams','newcommand']}},svg:{{fontCache:'local'}}}};</script>
<script defer src="/mathjax.js"></script><style>body{{background:#f5f4ef;color:#193a37}}main{{max-width:1050px}}header{{background:#173d39;border-left:8px solid #e1aa59}}
details{{background:white;padding:12px;border:1px solid #ccd9d0;border-radius:10px;margin:9px 0}}summary{{cursor:pointer;font-weight:650}}
.desk{{display:grid;grid-template-columns:minmax(190px,1fr) minmax(0,2.6fr);gap:20px}}aside{{padding:16px;background:#eaf0e7;border-radius:12px;align-self:start}}
aside a{{display:block;padding:5px}}a[aria-current=true]{{font-weight:bold}}.top{{border-bottom:1px solid #c7d4ca;padding-bottom:12px}}
input:not([type=radio]),select{{display:block;width:100%;font:inherit;padding:8px;border:1px solid #9caea3;border-radius:6px;background:white}}
.text,mjx-container[display=true]{{overflow-x:auto}}button:focus-visible,a:focus-visible{{outline:3px solid #bc7a24}}@media(max-width:700px){{.desk{{grid-template-columns:1fr}}main{{padding:12px}}}}</style>
<style>.help{{position:relative;display:inline-block;color:#185949;font-weight:bold;cursor:help}}.help span{{display:none;position:absolute;left:0;bottom:100%;min-width:12em;max-width:18em;padding:8px;background:#193a37;color:white;border-radius:6px;z-index:3;font-size:.85em;font-weight:normal}}.help:hover span,.help:focus span{{display:block}}</style>
<style>nav a[aria-current=page]{{background:#195745;color:white;font-weight:700;border-color:#195745;box-shadow:inset 0 -4px #e1aa59}}nav a:focus-visible{{outline:3px solid #bc7a24;outline-offset:2px}}[hidden]{{display:none!important}}</style>
<main><header><small>课程学习助手 / 个人工作区</small><h1>{title}</h1></header>
<nav class="top" aria-label="主导航">{''.join(links)}</nav>{content}</main></html>"""


def page(index, mode, result, data):
    chapter, card = data[index]
    course, topic, question, options, correct, reason, example = card
    first = {}
    for i, (_, c) in data.items():
        first.setdefault(c[0], i)
    ids = [i for i, (_, c) in data.items() if c[0] == course]
    eligible = [i for i in ids if supports(mode, data[i][1])]
    next_id = eligible[(eligible.index(index)+1) % len(eligible)]
    def link(i):
        target = mode if supports(mode, data[i][1]) else "review"
        return f'/?q={i}&amp;mode={target}'
    nav = "".join(f'<a href="{link(i)}" aria-current="{str(name == course).lower()}">{escape(name)}</a>'
                  for name, i in first.items())
    outline = ""
    for ch in dict.fromkeys(data[i][0] for i in ids):
        links = "".join(f'<a href="{link(i)}" aria-current="{str(index == i).lower()}">{escape(data[i][1][1])}</a>'
                        for i in ids if data[i][0] == ch)
        outline += f'<details {"open" if ch == chapter else ""}><summary>{escape(ch)}</summary>{links}</details>'
    modes = "".join(f'<a href="/?q={index}&amp;mode={k}" aria-current="{str(k == mode).lower()}">{v}</a>'
                    for k, v in MODES.items() if supports(k, card))
    fields = "".join(f'<label><input type="radio" name="a" value="{i}" required'
                     f'> {escape(text)}</label>'
                     for i, text in enumerate(options))
    if mode == "quiz":
        panel = f"<fieldset><legend>{escape(question)}</legend>{fields}</fieldset><button>核对并记录</button>"
    elif mode == "practice":
        panel = (f'<label>{escape(question)}<textarea name="answer" rows="5" style="width:100%" '
                 'maxlength="1000" required></textarea></label><button>提交并查看参考答案</button>')
    elif mode == "review":
        panel = f'<p class="text">{escape(reason)}</p><details><summary>{"对照例子" if options else "模型与原文依据"}</summary><p class="text">{escape(example)}</p></details><button>标为已复习</button>'
    elif mode == "rag":
        panel = ('<label>教材问题<input style="width:100%;padding:10px" name="question" maxlength="160" required '
                 'placeholder="例如：向量的点积如何计算？"></label><p>仅从当前科目的资料检索；线性代数可使用已同步的开放教材。</p><button>查证并回答</button>')
    else:
        panel = "<p>根据知识点生成概念、条件和反例。不读取教材，请核验生成内容。</p><button>生成并记录</button>"
    if mode in ("rag","model"):
        panel = chooser() + panel
    feedback = (f'<section><small>本次反馈 · 已保存</small><h2>{escape(result["topic"])}</h2><p>{escape(result["answer"])}</p><div class="text">{escape(result["feedback"])}</div></section>'
                if result else "")
    heading = "用课程资料核对一个问题" if mode == "rag" else topic
    skip = (f'<a href="{link(next_id)}">跳过，学习下一个</a>' if len(eligible) > 1 else
            '<a href="/library">本课暂无下一项，去补充知识点</a>')
    return layout("课后学习台", GUIDE + f'<small>当前课程 · 共 {len(ids)} 个知识点</small><nav>{nav}</nav><div class="desk"><aside><b>章节目录 {info("选择章节可以展开知识点；跳过不会记为完成。")}</b>{outline}</aside><div>'
                  f'<small>选择学习方式</small><nav>{modes}</nav><article><small>{escape(course)} / {escape(chapter)} · {MODES[mode]}</small><h2>{escape(heading)}</h2>'
                  f'<form method="post" action="/?q={index}&amp;mode={mode}">{panel}</form><p>{skip}</p></article>{feedback}</div></div>')


def application(env, respond):
    status = "200 OK"
    try:
        params = parse_qs(env["QUERY_STRING"])
        if (env["REQUEST_METHOD"] == "POST" and env.get("HTTP_ORIGIN")
                and urlsplit(env["HTTP_ORIGIN"]).netloc != env.get("HTTP_HOST")):
            status, body = "403 Forbidden", "请从本地学习台提交表单。"
        elif env["PATH_INFO"] == "/mathjax.js" and env["REQUEST_METHOD"] == "GET":
            asset = Path(__file__).parent / "vendor/mathjax/es5/tex-svg.js"
            respond(status, [("Content-Type", "application/javascript"), ("Cache-Control", "public, max-age=86400")])
            return [asset.read_bytes()]
        elif env["PATH_INFO"] == "/library" and env["REQUEST_METHOD"] in ("GET", "POST"):
            status, panel, location = library_ui.service(env, params, sorted({c[0] for _, c in catalog().values()}), {c[0] for c in CARDS})
            if location:
                respond(status, [("Location", location)])
                return [b""]
            body = layout("资料建课", panel)
        elif env["PATH_INFO"] == "/history" and env["REQUEST_METHOD"] == "GET":
            body = history_page(params)
        elif env["PATH_INFO"] != "/":
            status, body = "404 Not Found", "页面不存在"
        elif env["REQUEST_METHOD"] not in {"GET", "POST"}:
            status, body = "405 Method Not Allowed", "仅支持 GET 和 POST"
        else:
            index = int(params.get("q", ["0"])[0])
            mode = params.get("mode", ["quiz"])[0]
            data = catalog()
            if index not in data or mode not in MODES or not supports(mode, data[index][1]):
                raise ValueError
            course, topic, question, options, correct, reason, example = data[index][1]
            if env["REQUEST_METHOD"] == "POST":
                length = int(env.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= (16000 if mode == "practice" else 4096):
                    raise ValueError
                form = parse_qs(env["wsgi.input"].read(length).decode("ascii"))
                if mode == "quiz":
                    choice = int(form.get("a", ["-1"])[0])
                    if choice not in range(len(options)):
                        raise ValueError
                    answer = f"你的选择：{options[choice]}"
                    verdict = "答对了" if choice == correct else "再看一下这个概念"
                    feedback = f"{verdict}\n正确选项：{options[correct]}\n{reason}\n对照例子：{example}"
                elif mode == "practice":
                    answer = form.get("answer", [""])[0].strip()
                    if not 1 <= len(answer) <= 1000:
                        raise ValueError
                    feedback = (f"练习 #{index}：{question}\n参考答案（据本卡内容，不自动判分）：\n{reason}"
                                f"\n\n请核对：是否说清主要观点？依据是否支持你的表述？\n{example}")
                elif mode == "review":
                    answer, feedback = "已复习", reason + "\n" + example
                else:
                    evidence = None
                    if mode == "rag":
                        topic = form.get("question", [""])[0].strip()
                        if not 1 <= len(topic) <= 160:
                            raise ValueError
                        evidence = retrieve(course, topic)
                        if not evidence:
                            respond("200 OK", [("Content-Type", "text/html; charset=utf-8")])
                            return [layout("资料不足", f'<p>未命中当前科目的资料。请换关键词或按 README 导入对应科目的资料。</p><a href="/?q={index}&amp;mode=rag">重新提问</a>').encode()]
                    try:
                        feedback, answer = study.generate(course, topic, evidence, form.get("provider",["local"])[0])
                    except (OSError, ValueError, KeyError, AttributeError, TypeError):
                        respond("503 Service Unavailable", [("Content-Type", "text/html; charset=utf-8")])
                        return [layout("未生成复习卡", f'<p>请核对所选服务：本地需启动 Ollama 并下载模型；API 需有效地址、模型、密钥、网络和额度。本次未写入历史。</p><a href="/?q={index}&amp;mode={mode}">返回重试</a>').encode()]
                    if evidence:
                        feedback += "\n\n检索依据（请核对回答是否受其支持）：\n" + "\n".join(
                            f"[{i}] {source}\n{text}" for i, (source, text) in enumerate(evidence, 1))
                number = study.record(course, topic, MODES[mode], answer, feedback)
                respond("303 See Other", [("Location", f"/?q={index}&mode={mode}&event={number}")])
                return [b""]
            result = study.event(int(params["event"][0])) if "event" in params else None
            if result and (result["course"], result["mode"]) != (course, MODES[mode]):
                raise ValueError
            if result and mode == "practice" and not result["feedback"].startswith(f"练习 #{index}："):
                raise ValueError
            body = page(index, mode, result, data)
    except sqlite3.Error:
        status, body = "503 Service Unavailable", "学习记录暂时不可读写，请检查磁盘空间和 private 目录权限。"
    except (ValueError, UnicodeError) as exc:
        detail = str(exc) if env["PATH_INFO"] == "/library" and not isinstance(exc, UnicodeError) else ""
        panel = library_ui.tabs(params) if env["PATH_INFO"] == "/library" else ""
        status, body = "400 Bad Request", layout("输入无效", panel+f'<p>{escape(detail or "请检查题号、选项或文件编码。")}</p>', env["PATH_INFO"])
    data = body.encode("utf-8")
    respond(status, [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data)))])
    return [data]


if __name__ == "__main__":
    port = int(os.environ.get("STUDY_PORT", "8765"))
    with make_server("127.0.0.1", port, application) as server:
        print(f"课程学习助手：http://127.0.0.1:{port}/  （Ctrl+C 停止）", flush=True)
        server.serve_forever()
