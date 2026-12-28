import io
import base64
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import library_ui
import local_tools
import study


def pdf_sample():
    stream = b"BT /F1 14 Tf 20 80 Td (Linear algebra) Tj ET"
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 180 100]/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>",
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
               b"<</Length %d>>\nstream\n" % len(stream) + stream + b"\nendstream"]
    data, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    start = len(data)
    return (data + b"xref\n0 6\n0000000000 65535 f \n" +
            b"".join(b"%010d 00000 n \n" % n for n in offsets) +
            b"trailer\n<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % start)


def djvu_sample(text):
    def chunk(tag, payload):
        return tag + len(payload).to_bytes(4, "big") + payload + b"\0"*(len(payload)%2)
    info = bytes.fromhex("0064006418002c011601")
    body = b"DJVU" + chunk(b"INFO", info)
    if text:
        body += chunk(b"TXTa", len(text).to_bytes(3, "big") + text)
    return b"AT&T" + chunk(b"FORM", body)


def post(fields):
    raw = urlencode(fields).encode()
    return {"REQUEST_METHOD":"POST", "CONTENT_LENGTH":str(len(raw)), "wsgi.input":io.BytesIO(raw)}


class ImportModes(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext 未安装")
    def test_pdf_text_layer(self):
        self.assertIn("Linear algebra", library_ui.book_text("sample.pdf", pdf_sample()))

    @unittest.skipUnless(shutil.which("djvutxt") or (local_tools.ROOT/"private/djvu-tools/ucrt64/bin/djvutxt.exe").exists(), "djvutxt 未安装")
    def test_djvu_text_layer(self):
        # A one-page TXtz fixture created with djvused set-txt (page and line zones).
        sample = base64.b64decode("QVQmVEZPUk0AAABKREpWVUlORk8AAAAKAGQAZBgALAEWAVRYVHoAAAAs///JiKmA1woYKyniMrgL/2P0Ahzx/4JtCr8rxwUQKwuwnz7q3zgVp7Pv1nc=")
        self.assertIn("Linear algebra", library_ui.book_text("sample.djvu", sample))
        with self.assertRaisesRegex(ValueError, "文本层"):
            library_ui.book_text("scan.djv", djvu_sample(b""))

    def test_extension_is_not_enough(self):
        with self.assertRaises(ValueError):
            library_ui.book_text("wrong.pdf", b"plain text")

    def test_lora_preview_then_publish(self):
        with tempfile.TemporaryDirectory() as d, patch.object(study, "DB", Path(d)/"history.db"):
            with patch.object(local_tools, "generate_lora", return_value=("待核验正文", "LoRA · test")) as model:
                status, _, _ = library_ui.service(post(dict(course="微积分", chapter="极限", topic="连续", source="lora")), {}, [])
                self.assertTrue(status.startswith("303"))
                self.assertFalse(study.lessons())
                _, preview, _ = library_ui.service({"REQUEST_METHOD":"GET"}, {"draft":["1"]}, [])
                self.assertIn("待核验正文", preview)
                with self.assertRaisesRegex(ValueError, "课程正文"):
                    library_ui.service(post(dict(confirm="yes", edited="")), {"draft":["1"]}, [])
                library_ui.service(post(dict(confirm="yes", edited="核对后的定义")), {"draft":["1"]}, [])
                library_ui.service(post(dict(confirm="yes")), {"draft":["1"]}, [])
                model.assert_called_once()
                self.assertEqual(study.lessons()[0]["evidence"], "[]")
                self.assertEqual(study.lessons()[0]["summary"], "核对后的定义")
                self.assertIn("人工修订", study.lessons()[0]["model"])

    def test_missing_adapter_does_not_fallback(self):
        with tempfile.TemporaryDirectory() as d, patch.dict("os.environ", STUDY_ADAPTER=d):
            status, content, _ = library_ui.service(post(dict(course="线代",chapter="向量",topic="点积",source="lora")),{},[])
            self.assertTrue(status.startswith("503"))
            self.assertIn("未调用基准模型", content)
