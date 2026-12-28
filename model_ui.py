from html import escape
import os
from urllib.parse import urlsplit


def info(text):
    safe = escape(text)
    return f'<span class="help" tabindex="0" aria-label="{safe}">ⓘ<span role="tooltip">{safe}</span></span>'


def chooser():
    host = escape(urlsplit(os.environ.get("STUDY_API_BASE","https://api.openai.com/v1")).hostname or "未配置")
    model = escape(os.environ.get("STUDY_API_MODEL","未设置模型"))
    ready = bool(os.environ.get("STUDY_API_KEY") and os.environ.get("STUDY_API_MODEL"))
    return (f'<label>本次生成使用 {info("默认仅在本机推理。选择 API 即同意向指定服务发送本次问题和命中的教材摘录，服务商可能计费。")}'
            f'<select name="provider"><option value="local">本地 Ollama</option>'
            f'<option value="api" {"" if ready else "disabled"}>云端 API · {host} · {model}{"（未配置）" if not ready else ""}</option></select></label>'
            '<small>仅选择 API 才会发送本次请求；不发送整本书或历史。环境变量配置见 README。</small>')


GUIDE = """<details><summary>哪些功能需要模型？</summary>
<p><b>不需要：</b>整书分章阅读卡、自测、阅读、学习历史、联网检索与原文预览、删除。联网检索会向所选网站发送搜索词。</p>
<p><b>本地 Ollama 或云端 API：</b>模型复习卡、教材问答、单知识点 RAG 生成。每次默认本地，可在提交前切换。</p>
<p><b>仅本地微调模型：</b>LoRA 建课需要单独的基座与适配器，不使用 Ollama 或云端 API。</p></details>"""
