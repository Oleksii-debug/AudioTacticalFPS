import json
import unittest
import hashlib
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import verify_pdfium_source_candidate as v


class SourceCandidateTests(unittest.TestCase):
    def test_projections(self):
        samples = {
            "copy": (b"a\r\n", b"a\r\n"),
            "pdfium": (b"// a\n//b\nplain\n", b"a\nb\nplain\n"),
            "agg": (b"a\n\nb\n#ifndef X\nc\n", b"a\nb\n"),
            "lcms": (b"a\nb\n\nc\n", b"a\nb\n"),
            "openjpeg": (b"/*\na\n*/\nc\n", b"/*\na\n*/\n"),
            "tiff": (b"skip\n" + b"// x\n" * 22, b"x\n" * 21),
        }
        for method, (source, expected) in samples.items():
            with self.subTest(method=method):
                self.assertEqual(v.project(source, method), expected)
        with self.assertRaises(ValueError):
            v.project(b"x", "unknown")

    def test_strict_json(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}'):
            with self.assertRaises(ValueError):
                v.strict_json(raw)

    def test_evidence_and_source_binding(self):
        source = b"// license\n"
        notice = b"license\n"
        row = {"path": v.PREFIX + "a.txt", "bytes": len(notice),
               "sha256": hashlib.sha256(notice).hexdigest(),
               "base64": base64.b64encode(notice).decode()}
        raw = json.dumps({"wheel_sha256": v.WHEEL, "notices": [row]}).encode()
        rows = {"a.txt": ("LICENSE", v.blob(source), "pdfium", v.blob(notice))}
        with patch.multiple(v, ROWS=rows, RETAINED_SHA256=hashlib.sha256(raw).hexdigest()):
            result = v.audit(raw)
            self.assertEqual(result["notices"]["a.txt"]["local_source_projection"], "NOT_RUN")
            self.assertEqual(result["historical_build_source"], "NOT_ESTABLISHED")
            with self.assertRaises(ValueError):
                v.audit(raw + b" ")
            with TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "LICENSE").write_bytes(source)
                self.assertEqual(v.audit(raw, root)["notices"]["a.txt"]["local_source_projection"], "MATCH")
                (root / "LICENSE").write_bytes(source + b"changed")
                with self.assertRaises(ValueError):
                    v.audit(raw, root)


if __name__ == "__main__":
    unittest.main()
