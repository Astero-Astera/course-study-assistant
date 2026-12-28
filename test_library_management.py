from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import library_ui
import materials
import study
from test_import_modes import post


class LibraryManagement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(study, "DB", Path(tmp.name)/"test.sqlite")
        db.start()
        self.addCleanup(db.stop)

    def submit(self, **fields):
        return library_ui.service(post(fields), {}, ["线性代数", "练习课"], {"线性代数"})

    def test_guard_name_and_existence(self):
        for values in [dict(course_kind="existing", existing="不存在"), dict(course_kind="new", course="线性代数")]:
            with self.assertRaises(ValueError):
                self.submit(chapter="一", topic="点积", source="local", **values)

    def test_delete_keeps_history_and_other_courses(self):
        n = study.lora_draft("练习课", "一", "点积", "生成稿", "标签")
        study.publish(n, "生成稿", "标签")
        pending = study.draft("练习课", "二", "点积", [])
        other = study.draft("其他课程", "一", "点积", [])
        study.record("练习课", "点积", "复习", "", "旧记录")
        for target, repeat in [("线性代数","线性代数"), ("练习课","其他课程")]:
            with self.assertRaises(ValueError):
                self.submit(action="delete", target=target, repeat=repeat)
        self.assertTrue(study.lesson(n))
        self.assertEqual(self.submit(action="delete", target="练习课", repeat="练习课")[0], "303 See Other")
        self.assertFalse(study.lesson(n) or study.lesson(pending) or study.preview(n))
        self.assertTrue(study.lesson(other))
        self.assertEqual(len(study.recent("练习课")), 1)

    def test_online_draft_cites_live_directory(self):
        index = '<a href="./chapter_test/regression.html">线性回归</a><a href="https://example.org/x">线性回归</a>'
        page = "<main><p>最小二乘法以残差平方和作为目标来拟合回归参数。</p></main>"
        with patch.object(materials, "read_web", side_effect=[index, page]) as web:
            result = self.submit(course_kind="new", course="回归分析", chapter="拟合", topic="最小二乘",
                                 source="online", keyword="线性回归")
            self.assertEqual(result[2], "/library?draft=1")
            self.assertEqual(web.call_args.args[0], "https://zh.d2l.ai/chapter_test/regression.html")
            self.assertIn(web.call_args.args[0], study.lesson(1)["evidence"])
            self.assertFalse(study.lessons())
        with patch.object(materials, "read_web", return_value=index):
            result = self.submit(course_kind="existing", existing="练习课", chapter="二", topic="点积",
                                 source="online", keyword="完全无关")
            self.assertIn("没有命中", result[1])
            self.assertFalse(study.lesson(2))
