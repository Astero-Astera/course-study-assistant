import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import book_course
import library_ui
import materials
import study
from test_import_modes import post


class CourseTools(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = patch.object(study, "DB", Path(folder.name)/"course.sqlite3")
        db.start()
        self.addCleanup(db.stop)

    def test_book_and_scoped_removal(self):
        text = "第一章 极限\n### 数列\n数列收敛。\n### 函数\n函数极限。\n第二章 连续\n连续的定义。"
        def submit(**fields):
            return library_ui.service(post(fields), {}, [], ())
        result = submit(action="book", course="分析", filename="讲义.md",text=text)
        self.assertEqual(result[2], "/?q=1001&mode=review")
        self.assertEqual([r["topic"] for r in study.lessons()][:2],["数列","函数"])
        self.assertIn("连续的定义",study.lessons()[-1]["summary"])
        with self.assertRaises(ValueError):
            submit(action="book", course="分析",filename="讲义.md",text=text)
        submit(action="book", course="其他",filename="讲义.md",text=text)
        study.record("分析","函数","复习","","")
        with self.assertRaises(ValueError):
            submit(action="remove-unit", unit=1, scope="chapter", repeat="其他")
        submit(action="remove-unit", unit=1, scope="topic", repeat="数列")
        self.assertTrue(study.lesson(2))
        submit(action="remove-unit", unit=2, scope="chapter", repeat="第一章 极限")
        self.assertEqual([r["id"] for r in study.lessons()],[3,4,5,6])
        self.assertEqual(len(study.recent("分析")),1)

    def test_plain_book(self):
        rows = book_course.outline("列表：一组有序元素。\n映射：按键查找。\n集合：元素唯一。","笔记.txt")
        self.assertGreater(len(set(r[0] for r in rows)),1)
        self.assertIn("元素唯一",rows[-1][2])
        with self.assertRaises(ValueError):
            book_course.outline("### 只有标题","空书")

    def test_api_payload_and_result(self):
        with patch.dict("os.environ",STUDY_API_KEY="dummy",STUDY_API_MODEL="example",STUDY_API_BASE="https://example.org/v1"), patch("study.build_opener") as opener:
            response = {"choices":[{"message":{"content":"模拟输出"}}],"usage":{"total_tokens":17}}
            opener.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
            text, tag = study.generate("线代","点积",[("来源","教材片段")],"api")
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,"https://example.org/v1/chat/completions")
            self.assertEqual(req.headers["Authorization"],"Bearer dummy")
            self.assertIn("教材片段",json.loads(req.data)["messages"][-1]["content"])
            self.assertEqual(text,"模拟输出")
            self.assertIn("17",tag)

    def test_missing_key(self):
        with patch.dict("os.environ",STUDY_API_KEY=""), patch("study.build_opener") as op:
            with self.assertRaises(ValueError):
                study.generate("线代","点积",provider="api")
            op.assert_not_called()

    def test_external_evidence(self):
        data = {"query":{"pages":[{"pageid":23,"title":"经济学","extract":"机会成本指放弃的最佳替代方案的价值。"}]}}
        with patch.object(materials,"read_web",return_value=json.dumps(data)):
            refs = materials.online_evidence("经济学","机会成本","wikibooks")
            self.assertIn("curid=23",refs[0][0])
