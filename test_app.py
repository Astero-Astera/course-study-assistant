import io
import unittest
from wsgiref.util import setup_testing_defaults

from app import CARDS, application


def request(query="", answer=None):
    env = {}
    setup_testing_defaults(env)
    env["QUERY_STRING"] = query
    if answer is not None:
        env.update(REQUEST_METHOD="POST", CONTENT_LENGTH=str(len(answer)))
        env["wsgi.input"] = io.BytesIO(answer)
    result = []
    body = b"".join(application(env, lambda status, headers: result.append(status)))
    return result[0], body.decode()


class PracticeTests(unittest.TestCase):
    def test_no_explanation_before_attempt(self):
        self.assertNotIn("正确选项：", request()[1])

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
