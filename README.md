# 课程学习助手：从一道错题回到一个知识点

本项目为浙江树人学院《人工智能及其应用》研究生课程期末大作业。

本地单用户学习台。独立选择课程与学习方式：固定题库自测、知识点复习、无检索模型复习卡、带来源的教材问答。学习历史保存在 `private/study.sqlite3`，记录时间、课程、方式、问题或主题、作答及反馈；页面显示最近 30 条。此数据库和模型权重不应公开。三道 AI 辅助编写的示例不是正式评测集。

## 运行与验证

在本目录打开 PowerShell，使用 Python 3.10 或更高版本，无需安装第三方依赖。

```powershell
python app.py
```

浏览器访问 <http://127.0.0.1:8765/>。停止服务按 `Ctrl+C`。在第二个终端进入同一目录，运行 `python -B -m unittest -v`。示例验收：线性代数题选“秩等于 m”，应显示反例；改选“秩等于 n”，应显示“答对了”。仅供本机课堂演示，不是公网生产服务器。

| 路径 | 当前作用 |
|---|---|
| `app.py` | 示例题卡、HTML 渲染、WSGI 请求校验与本机启动入口 |
| `study.py` | 本地 SQLite 学习历史与 Ollama 聊天接口 |
| `materials.py` | 同步一章开放教材、按科目索引本地文本、按词项检索前三段 |
| `test_app.py` | 检查做题前隐藏解释、逐题逐选项反馈、非法输入 |
| `工程与提交指南.md` | 仓库边界、开发里程碑、复跑及交付核对 |
| `设计与评测工作单.md` | 规划中的其他模块、消融方案与报告证据 |

## 本机模型

已实测的默认基准是 [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)（Apache 2.0），Ollama 标签 `qwen2.5:0.5b`，本机 ID `a8b0c5157701`、494.03M 参数、Q4_K_M、约 397 MB。针对 RTX 5070 Ti Laptop 约 12 GiB 显存，更大的可选模型是 [Qwen2.5-7B-Instruct](https://ollama.com/library/qwen2.5:7b)，其量化权重约 4.7 GB。两者使用相同调用程序；不会在失败时静默换模型。应用显式使用 `num_ctx=4096`、`temperature=0`、`num_predict=512`，保存接口返回的输入和输出 token 数，无按次云 API 账单。

本项目使用仓库内忽略的模型目录。在项目目录开一个 PowerShell 窗口，**若已有使用这个目录的服务，无需再次启动**；若 11434 已被使用，先确认原 Ollama 服务使用哪个目录，避免重复下载。服务重启时须保持同一模型目录：

```powershell
$env:OLLAMA_MODELS = Join-Path $PWD 'private\models'
ollama serve
```

在第二个窗口执行（已存在且能运行的模型无需重新下载）：

```powershell
ollama pull qwen2.5:0.5b
ollama list
ollama show qwen2.5:0.5b
ollama run qwen2.5:0.5b "用一句中文解释向量点积。"
```

升级或对比 7B：在同一模型服务下执行 `ollama pull qwen2.5:7b`（网络中断后可续传）；成功后在启动网页的 PowerShell 中设置 `$env:STUDY_MODEL='qwen2.5:7b'` 并重启 `python app.py`。恢复小模型可显式设回 `qwen2.5:0.5b`。推理使用的量化权重不是可直接训练的 LoRA 适配器。

不要把模型标签当成不可变版本。正式评测时保留 `ollama list` 中的 ID、`ollama show` 的参数规模与量化类型，以及 Ollama 版本。自测和固定知识点复习不需要启动 Ollama。模型服务或模型不可用时，网页提示失败，不用预设答案填充。

## 教材问答

在项目目录执行 `python materials.py`（Windows 需有 `curl.exe`）。从[《动手学深度学习》中文版线性代数章节](https://zh.d2l.ai/chapter_preliminaries/linear-algebra.html)抓取正文段落，缓存在本机；来源见[教材主页](https://zh.d2l.ai/)，教材正文采用 CC BY-SA 许可，本仓库不分发现成缓存。重新同步后，网页内容与段落编号可能随上游变化；评测时冻结所用快照。选择“线性代数 → 教材问答”，提问“向量的点积如何计算？”，核对生成文本下的实际召回段落。只支持这个明确的网络资料源，不是全网搜索。

也可将本人笔记或授权教材导出为 UTF-8 `.txt`，用空行分段，放进 `private/notes/algebra/`、`private/notes/ml/` 或 `private/notes/python/`。目录可手工新建，每个文件不超过 2 MB。网页按课程读取这些文本，按中文二元组及英文词检索最多三段；词面匹配可能遗漏同义表达。没有匹配片段时不调用模型。公式图片、扫描版 PDF、Word 排版及 OCR 暂不支持。

**实验边界：** 上述教材读取是 RAG，不改变权重。本版本没有训练或验证 LoRA 适配器，也没有正式质量评测。独立实验时应由本人确认教材许可、编写训练样本、另留测试章节，并比较同一问题下的基准与微调版本。不能把“无检索复习卡”和“教材问答”的简单差异直接作为消融结论，两者的提示形式也不同。本代码由 AI 辅助编写，请如实记录本人核验、更改与实测的部分。
