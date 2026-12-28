import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import materials
import study
from test_app import request


class CoursePracticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(study, "DB", Path(tmp.name) / "study.sqlite3")
        db.start()
        self.addCleanup(db.stop)

    def test_wiki_partial_extract_and_siblings(self):
        titles = ["卫生经济学", "卫生经济学/绪论", "经济学", "宏观经济学"]
        def api(url):
            args = parse_qs(urlsplit(url).query)
            if "generator" in args:
                self.assertNotIn("exlimit", args)
                pages = [dict(pageid=i+1, title=t, index=i) for i, t in enumerate(titles)]
                pages[0]["extract"] = "旧接口只返回这个摘要。"
            else:
                idx = int(args["pageids"][0])-1
                pages = [dict(extract="== 稀缺性 ==\n资源有限，因此需要取舍。" if idx == 2 else "这是教材正文。")]
            return json.dumps({"query": {"pages": pages}})
        with patch.object(materials, "read_web", side_effect=api):
            units = materials.online_course("经济学", "wikibooks")
            self.assertEqual([u[0] for u in units], ["经济学 · 稀缺性","卫生经济学","宏观经济学","卫生经济学/绪论"])
            self.assertIn("curid=3", units[0][3][0][0])

    def test_book_practice_submission_and_removal(self):
        text = "机会成本是指被放弃的最佳替代方案的价值。"
        units = [("选择", "机会成本", text, [("教材第 2 页", text)])]
        n = study.save_book("经济学", units, online=True)
        self.assertIsNone(study.save_book("经济学", units, online=True, append=True))
        self.assertEqual(len(study.lessons()), 1)
        query = f"q={1000+n}&mode=practice"
        self.assertIn("什么是“机会成本”", request(query)[1])
        self.assertNotIn(text, request(query)[1])
        self.assertTrue(request(query, b"answer=+")[0].startswith("400"))
        self.assertFalse(study.recent())
        _, body = request(query, urlencode({"answer":"次优选择的价值"}).encode())
        for expected in (text, "教材第 2 页", "次优选择的价值"):
            self.assertIn(expected, body)
        study.remove_course("经济学", number=n)
        self.assertTrue(request(query)[0].startswith("400"))
        self.assertIn("什么是“机会成本”", request(path="/history")[1])

    def test_drafts_only_get_questions_on_publication(self):
        for n in (study.draft("课程","章节","主题",[]),
                  study.lora_draft("课程","章节","主题","待确认","模型")):
            self.assertTrue(request(f"q={1000+n}&mode=practice")[0].startswith("400"))
            study.publish(n, "人工确认后的内容。", "模型")
            study.publish(n, "重复发布。", "模型")
            self.assertTrue(study.lessons()[-1]["prompt"])
            self.assertEqual(study.lesson(n)["summary"], "人工确认后的内容。")
