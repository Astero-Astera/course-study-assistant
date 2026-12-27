"""Local, dependency-free practice module. Run with: python app.py"""

from html import escape
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server
import sqlite3
import study
from materials import retrieve


# AI-authored teaching examples, not a held-out evaluation set.
CARDS = (
    ("线性代数", "秩与解的唯一性", "对实矩阵 A（m 行 n 列），Ax=b 已知有解。什么条件保证解唯一？",
     ("A 的秩等于 m", "A 的秩等于 n", "b 不是零向量"), 1,
     "任意两解之差属于 A 的零空间。有解时，唯一性等价于零空间只有零向量，即 A 满列秩。",
     "取 A=[1 0]、b=1：A 满行秩，但第二个未知数仍可任取。"),
    ("机器学习", "验证集与数据泄漏", "做五折交叉验证时，标准化所用的均值和方差应从哪里估计？",
     ("全部样本", "每折的验证部分", "每折的训练部分"), 2,
     "每折只用训练部分拟合变换，然后用同一变换处理该折验证部分。",
     "即使没有使用标签，全体样本的均值也包含了验证集的分布信息。"),
    ("Python 程序设计", "可变对象与绑定", "执行 a=[1]; b=a; b.append(2) 后，a 的值是什么？",
     ("[1, 2]", "[1]", "[2]"), 0,
     "赋值让两个名称指向同一个列表；append 修改列表本身，而不是创建新列表。",
     "改成 b=a.copy() 再追加，此时修改的是另一个列表。"),
)


MODES = {"quiz": "题目自测", "review": "知识点复习", "model": "模型复习卡", "rag": "教材问答"}


def history_page():
    items = "".join(f'<li><small>{escape(row["stamp"])} · {escape(row["course"])} · {escape(row["mode"])}</small>'
                    f'<h3>{escape(row["topic"])}</h3><p>{escape(row["answer"])}</p>'
                    f'<div class="text">{escape(row["feedback"])}</div></li>' for row in study.recent())
    return layout("学习历史", '<a href="/">返回学习台</a><p>最近 30 条完成记录，从新到旧排列。仅保存在本机。</p>'
                  + (f'<ol>{items}</ol>' if items else "<article>还没有学习记录。完成第一次自测或复习后，在这里回看。</article>"))


def layout(title, content):
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} · 课程学习助手</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f2f4ed;color:#18352f;font:17px/1.65 system-ui,sans-serif}}
main{{max-width:850px;margin:3vh auto;padding:20px}}header{{background:#163f35;color:#fff;padding:26px;border-radius:16px}}h1,h2,h3{{line-height:1.3}}
nav,form.actions{{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}}a{{color:#185949}}nav a{{padding:6px 12px;border:1px solid #9ab2a6;border-radius:8px;text-decoration:none}}
nav a[aria-current=true],button{{background:#195745;color:#fff}}article,section,li{{background:white;margin:13px 0;padding:20px;border-radius:12px;border:1px solid #c7d4ca}}
label{{display:block;padding:9px;margin:6px 0;background:#eff5f0;border-radius:6px;cursor:pointer}}button{{font:inherit;padding:8px 18px;border:0;border-radius:8px;cursor:pointer}}
fieldset{{border:0;padding:0}}legend{{font-weight:bold}}.text{{white-space:pre-wrap;overflow-wrap:anywhere}}small{{font-size:.86em}}ol{{padding:0;list-style:none}}</style>
<main><header><small>个人学习空间 / 课程学习助手</small><h1>{title}</h1></header>{content}</main></html>"""


def page(index, mode="quiz", result=None):
    course, topic, question, options, correct, reason, example = CARDS[index]
    nav = "".join(f'<a href="/?q={i}&amp;mode={mode}" aria-current="{str(i == index).lower()}">{escape(c[0])}</a>'
                  for i, c in enumerate(CARDS))
    modes = "".join(f'<a href="/?q={index}&amp;mode={k}" aria-current="{str(k == mode).lower()}">{v}</a>'
                    for k, v in MODES.items())
    fields = "".join(f'<label><input type="radio" name="a" value="{i}" required'
                     f'> {escape(text)}</label>'
                     for i, text in enumerate(options))
    if mode == "quiz":
        panel = f"<fieldset><legend>{escape(question)}</legend>{fields}</fieldset><button>核对并记录</button>"
    elif mode == "review":
        panel = f"<p>{escape(reason)}</p><p>对照例子：{escape(example)}</p><button>标为已复习</button>"
    elif mode == "rag":
        panel = ('<label>教材问题<input style="width:100%;padding:10px" name="question" maxlength="160" required '
                 'placeholder="例如：向量的点积如何计算？"></label><p>仅从当前科目的资料检索；线性代数可使用已同步的开放教材。</p><button>查证并回答</button>')
    else:
        panel = f"<p>用本机 {study.MODEL} 生成概念、条件和反例。这是无检索基线，不读取教材；请核验生成内容。</p><button>生成并记录</button>"
    feedback = (f'<section><small>本次反馈 · 已保存</small><h2>{escape(result["topic"])}</h2><p>{escape(result["answer"])}</p><div class="text">{escape(result["feedback"])}</div></section>'
                if result else "")
    heading = "用课程资料核对一个问题" if mode == "rag" else topic
    return layout("课后学习台", f'<p><a href="/history">查看学习历史</a></p><small>01 / 科目</small><nav>{nav}</nav>'
                  f'<small>02 / 学习方式</small><nav>{modes}</nav><article><small>{course} · {MODES[mode]}</small><h2>{heading}</h2>'
                  f'<form method="post" action="/?q={index}&amp;mode={mode}">{panel}</form></article>{feedback}')


def application(env, respond):
    status = "200 OK"
    try:
        if env["PATH_INFO"] == "/history" and env["REQUEST_METHOD"] == "GET":
            body = history_page()
        elif env["PATH_INFO"] != "/":
            status, body = "404 Not Found", "页面不存在"
        elif env["REQUEST_METHOD"] not in {"GET", "POST"}:
            status, body = "405 Method Not Allowed", "仅支持 GET 和 POST"
        else:
            params = parse_qs(env["QUERY_STRING"])
            index = int(params.get("q", ["0"])[0])
            mode = params.get("mode", ["quiz"])[0]
            if not 0 <= index < len(CARDS) or mode not in MODES:
                raise ValueError
            course, topic, _, options, correct, reason, example = CARDS[index]
            if env["REQUEST_METHOD"] == "POST":
                length = int(env.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= 4096:
                    raise ValueError
                form = parse_qs(env["wsgi.input"].read(length).decode("ascii"))
                if mode == "quiz":
                    choice = int(form.get("a", ["-1"])[0])
                    if choice not in range(len(options)):
                        raise ValueError
                    answer = f"你的选择：{options[choice]}"
                    verdict = "答对了" if choice == correct else "再看一下这个概念"
                    feedback = f"{verdict}\n正确选项：{options[correct]}\n{reason}\n对照例子：{example}"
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
                        feedback, answer = study.generate(course, topic, evidence)
                    except (OSError, ValueError, KeyError, AttributeError, TypeError):
                        respond("503 Service Unavailable", [("Content-Type", "text/html; charset=utf-8")])
                        return [layout("未生成复习卡", f'<p>请检查本机 Ollama 是否已启动，且已下载 {study.MODEL}。本次未写入历史。</p><a href="/?q={index}&amp;mode={mode}">返回重试</a>').encode()]
                    if evidence:
                        feedback += "\n\n检索依据（请核对回答是否受其支持）：\n" + "\n".join(
                            f"[{i}] {source}\n{text}" for i, (source, text) in enumerate(evidence, 1))
                number = study.record(course, topic, MODES[mode], answer, feedback)
                respond("303 See Other", [("Location", f"/?q={index}&mode={mode}&event={number}")])
                return [b""]
            result = study.event(int(params["event"][0])) if "event" in params else None
            if result and (result["course"], result["mode"]) != (course, MODES[mode]):
                raise ValueError
            body = page(index, mode, result)
    except sqlite3.Error:
        status, body = "503 Service Unavailable", "学习记录暂时不可读写，请检查磁盘空间和 private 目录权限。"
    except (ValueError, UnicodeError):
        status, body = "400 Bad Request", '<html lang="zh-CN"><meta charset="utf-8"><p>题号或选项无效。</p><a href="/">返回自测</a></html>'
    data = body.encode("utf-8")
    respond(status, [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data)))])
    return [data]


if __name__ == "__main__":
    with make_server("127.0.0.1", 8765, application) as server:
        print("课程学习助手：http://127.0.0.1:8765/  （Ctrl+C 停止）", flush=True)
        server.serve_forever()
