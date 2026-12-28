import io
import unittest
import tempfile
import zipfile
from email.message import EmailMessage
from email import policy
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from app import CARDS, application
import study
import materials
import library_ui


def request(query="", answer=None, path="/"):
    env = {}
    setup_testing_defaults(env)
    env["QUERY_STRING"] = query
    env["PATH_INFO"] = path
    if answer is not None:
        env.update(REQUEST_METHOD="POST", CONTENT_LENGTH=str(len(answer)))
        env["wsgi.input"] = io.BytesIO(answer)
    result = []
    body = b"".join(application(env, lambda status, headers: result.append((status, dict(headers)))))
    status, headers = result[0]
    if status.startswith("303"):
        return request(headers["Location"].split("?", 1)[1])
    return status, body.decode()


class PracticeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = patch.object(study, "DB", Path(folder.name) / "events.db")
        db.start()
        self.addCleanup(db.stop)

    def test_review_history(self):
        request("q=2&mode=review", b"")
        self.assertIn("已复习", request(path="/history")[1])
        request("q=2&mode=review&event=1")
        self.assertEqual(len(study.recent()), 1)

    def test_model_failure_not_recorded(self):
        with patch.object(study, "generate", side_effect=OSError):
            self.assertTrue(request("mode=model", b"")[0].startswith("503"))
        self.assertFalse(study.recent())

    def test_model_success(self):
        with patch.object(study, "generate", return_value=("测试用复习卡", "测试模型")):
            self.assertIn("测试用复习卡", request("mode=model", b"")[1])
        self.assertEqual(study.recent()[0]["mode"], "模型复习卡")

    def test_course_filtered_materials(self):
        with patch.object(materials, "PRIVATE", study.DB.parent):
            folder = materials.PRIVATE / "notes" / "python"
            folder.mkdir(parents=True)
            (folder / "课堂笔记.txt").write_text("列表赋值不创建副本。", encoding="utf-8")
            self.assertFalse(materials.retrieve("线性代数", "列表赋值"))
            body = urlencode({"question": "列表赋值"}).encode()
            with patch.object(study, "generate", return_value=("参考 [1]", "测试模型")) as call:
                _, html = request("q=2&mode=rag", body)
                self.assertIn("课堂笔记.txt", html)
                self.assertIn("列表赋值不创建副本", call.call_args.args[2][0][1])
                _, missing = request("q=0&mode=rag", body)
                self.assertIn("资料不足", missing)
                self.assertEqual(call.call_count, 1)

    def test_no_explanation_before_attempt(self):
        self.assertNotIn("正确选项：", request()[1])

    def test_skip_does_not_write_history(self):
        self.assertIn('href="/?q=3&amp;mode=quiz">跳过', request()[1])
        self.assertIn("点积与正交", request("q=3")[1])
        self.assertFalse(study.recent())

    def test_history_filtered_before_limit(self):
        study.record("一", "可见主题", "知识点复习", "", "")
        for _ in range(31):
            study.record("二", "隐藏主题", "题目自测", "", "")
        _, page = request(urlencode({"course":"一","mode":"知识点复习"}), path="/history")
        self.assertIn("可见主题", page)
        self.assertNotIn("隐藏主题", page)

    def test_word_body(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>点积</w:t></w:r></w:p></w:document>')
        self.assertEqual(library_ui.book_text("书.docx", buf.getvalue()), "点积")
        with self.assertRaises(ValueError):
            library_ui.book_text("损坏.docx", b"not a document")

    def test_local_import_preview_and_publish(self):
        msg = EmailMessage(policy=policy.HTTP)
        msg.set_type("multipart/form-data")
        for name,value in {"course":"新课程","chapter":"第一章","topic":"点积","source":"local","upload":"点积是对应分量乘积之和。"}.items():
            part = EmailMessage()
            part.set_content(value, charset="utf-8")
            part.add_header("Content-Disposition","form-data",name=name, **({"filename":"sample.txt"} if name=="upload" else {}))
            msg.attach(part)
        raw = msg.as_bytes().split(b"\r\n\r\n",1)[1]
        env = dict(REQUEST_METHOD="POST", CONTENT_LENGTH=str(len(raw)), CONTENT_TYPE=str(msg["Content-Type"]))
        env["wsgi.input"] = io.BytesIO(raw)
        status, _, location = library_ui.service(env, {}, [])
        self.assertEqual((status, location), ("303 See Other","/library?draft=1"))
        self.assertFalse(study.lessons())
        _, preview = request("draft=1", path="/library")
        self.assertIn("sample.txt", preview)
        with patch.object(study, "generate", return_value=("测试卡片", "测试模型")) as model:
            _, html = request("draft=1", b"confirm=yes", path="/library")
            self.assertIn("测试卡片", html)
            request("draft=1", b"confirm=yes", path="/library")
            model.assert_called_once()
        self.assertIn("sample.txt", materials.retrieve("新课程","点积")[0][0])

    def test_each_choice(self):
        for i, card in enumerate(CARDS):
            for j in range(len(card[3])):
                with self.subTest(card=i, choice=j):
                    status, html = request(f"q={i}", f"a={j}".encode())
                    self.assertEqual(status, "200 OK")
                    self.assertIn("答对了" if j == card[4] else "再看一下这个概念", html)
                    self.assertIn(card[5], html)

    def test_bad_input(self):
        for query, answer in [("q=-1", None), ("q=no", None), ("q=8", None),
                              ("q=0", b""), ("q=0", b"a=4")]:
            self.assertEqual(request(query, answer)[0], "400 Bad Request")
