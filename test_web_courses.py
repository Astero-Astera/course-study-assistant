import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import library_ui
import materials
import study
from test_import_modes import post


class WebCourses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(study, "DB", Path(tmp.name)/"test.sqlite")
        db.start()
        self.addCleanup(db.stop)

    def submit(self, existing=False):
        return library_ui.service(post(dict(action="web-course", course_kind="existing" if existing else "new",
                                             course="程序设计", existing="程序设计", keyword="Python",source="pydocs")),
                                  {"web":["1"]}, ["程序设计"] if existing else [])

    def test_create_and_append(self):
        pages = [("教程","列表","https://example.org/a",["列表保存元素。"]),
                 ("教程","字典","https://example.org/b",["字典保存键值对。"])]
        with patch.object(materials,"online_pages", return_value=pages[:1]):
            self.assertEqual(self.submit()[0], "303 See Other")
        with patch.object(materials,"online_pages", return_value=pages):
            self.assertEqual(self.submit(True)[0], "303 See Other")
            self.assertIn("没有重复添加",self.submit(True)[1])
        rows = study.lessons()
        self.assertEqual([r["chapter"] for r in rows],["列表","字典"])
        self.assertIn("https://example.org/a",rows[0]["evidence"])

    def test_failed_second_page_leaves_no_lessons(self):
        def broken(*args, **kwargs):
            yield "教程","甲","https://example.org/a",["入门知识。"]
            raise OSError("模拟断网")
        with patch.object(materials,"online_pages",broken):
            self.assertTrue(self.submit()[0].startswith("503"))
        with patch.object(materials,"online_pages",return_value=[]):
            self.assertIn("没有匹配",self.submit()[1])
        self.assertFalse(study.lessons())

    def test_navigation(self):
        for mode, label in [({},"生成单个知识点"),({"whole":["1"]},"本地整书建课"),({"web":["1"]},"网络整课建课")]:
            page = app.layout("资料建课",library_ui.service({"REQUEST_METHOD":"GET"},mode,[])[1])
            self.assertEqual(page.count('aria-current="page"'),2)
            self.assertIn('aria-current="page">资料建课',page)
            self.assertIn('aria-current="page">'+label,page)
        self.assertIn('aria-current="page">学习台',app.layout("课后学习台",""))
        self.assertIn('aria-current="page">学习历史',app.history_page({}))
