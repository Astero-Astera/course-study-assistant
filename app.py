"""Local, dependency-free practice module. Run with: python app.py"""

from html import escape
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server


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


def page(index, choice=None, message=""):
    course, topic, question, options, correct, reason, example = CARDS[index]
    nav = "".join(f'<a href="/?q={i}" aria-current="{str(i == index).lower()}">{escape(c[0])}</a>'
                  for i, c in enumerate(CARDS))
    fields = "".join(f'<label><input type="radio" name="a" value="{i}" required'
                     f'{" checked" if i == choice else ""}> {escape(text)}</label>'
                     for i, text in enumerate(options))
    feedback = ""
    if choice is not None:
        feedback = (f'<section><h2>{"答对了" if choice == correct else "再看一下这个概念"}</h2>'
                    f'<p>正确选项：{escape(options[correct])}</p><p>{escape(reason)}</p>'
                    f'<p><b>对照例子：</b>{escape(example)}</p>'
                    f'<a href="/?q={(index + 1) % len(CARDS)}">练下一题 →</a></section>')
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>课程学习助手 · 自测</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f4f3ed;color:#18332d;font:17px/1.7 system-ui,sans-serif}}
main{{max-width:780px;margin:4vh auto;padding:20px}}header{{border-bottom:2px solid #246650}}
h1{{font-size:clamp(28px,5vw,44px);margin:.15em 0}}nav{{display:flex;gap:14px;flex-wrap:wrap;margin:18px 0}}
a{{color:#185c4c}}a[aria-current=true]{{font-weight:bold}}article,section{{background:#fff;padding:clamp(16px,4vw,32px);border:1px solid #ccd6ca;border-radius:14px;margin:16px 0}}
label{{display:block;padding:9px;margin:8px 0;background:#f1f5f1;border-radius:6px;cursor:pointer}}
button{{background:#195745;color:white;border:0;border-radius:6px;padding:10px 20px;font:inherit;cursor:pointer}}
fieldset{{border:0;padding:0}}legend{{font-weight:650}}small{{color:#476157}}</style>
<main><header><small>课程学习助手 / 概念练习</small><h1>课后自测台</h1><p>选一门课，先独立作答，再用对照例子检查自己的理由。</p></header>
<nav aria-label="课程">{nav}</nav><article><small>示例 {index + 1} / {len(CARDS)} · {course}</small>
<h2>{topic}</h2><form method="post" action="/?q={index}"><fieldset><legend>{escape(question)}</legend>{fields}</fieldset>
<p role="alert">{escape(message)}</p><button>核对答案</button></form></article>{feedback}
<small>本地练习 · 不记录姓名或作答历史 · 题库示例不参与正式评测</small></main></html>"""


def application(env, respond):
    status = "200 OK"
    try:
        if env["PATH_INFO"] != "/":
            status, body = "404 Not Found", "页面不存在"
        elif env["REQUEST_METHOD"] not in {"GET", "POST"}:
            status, body = "405 Method Not Allowed", "仅支持 GET 和 POST"
        else:
            index = int(parse_qs(env["QUERY_STRING"]).get("q", ["0"])[0])
            if not 0 <= index < len(CARDS):
                raise ValueError
            choice = None
            if env["REQUEST_METHOD"] == "POST":
                length = int(env.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= 256:
                    raise ValueError
                form = parse_qs(env["wsgi.input"].read(length).decode("ascii"))
                choice = int(form.get("a", ["-1"])[0])
                if choice not in range(len(CARDS[index][3])):
                    raise ValueError
            body = page(index, choice)
    except (ValueError, UnicodeError):
        status, body = "400 Bad Request", '<html lang="zh-CN"><meta charset="utf-8"><p>题号或选项无效。</p><a href="/">返回自测</a></html>'
    data = body.encode("utf-8")
    respond(status, [("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data)))])
    return [data]


if __name__ == "__main__":
    with make_server("127.0.0.1", 8765, application) as server:
        print("课程学习助手：http://127.0.0.1:8765/  （Ctrl+C 停止）", flush=True)
        server.serve_forever()
