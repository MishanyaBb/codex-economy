import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import eco_log


class LogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "Editor.log"
        parser = argparse.ArgumentParser()
        eco_log.register(parser.add_subparsers(required=True))
        self.parser = parser

    def invoke(self, *args):
        parsed = self.parser.parse_args(["log", str(self.path), *args])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = parsed.run(parsed)
        return code, out.getvalue(), err.getvalue()

    def test_failed_build_even_when_filtered_errors_absent(self):
        self.path.write_text("Build completed with a result of Failed in 2 seconds\n", encoding="utf8")
        code, out, _ = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("Build: Failed", out)

    def test_compiler_and_stack(self):
        self.path.write_text("Assets/Foo.cs(12,4): error CS1002: expected\n" * 2 +
                             "System.NullReferenceException: bad\n   at Foo.Bar()\n"
                             "Assets/Foo.cs(3,1): warning CS1234: unused\n", encoding="utf8")
        code, out, _ = self.invoke("--limit", "2")
        self.assertEqual(code, 1)
        for part in ("[2] Assets/Foo.cs(12,4)", "at Foo.Bar()", "Warnings: 1", "Errors: 3"):
            self.assertIn(part, out)

    def test_cursor_append_rotation(self):
        self.path.write_bytes(b"initial\n")
        code, mark, _ = self.invoke("--mark")
        self.assertEqual(code, 0)
        with self.path.open("ab") as f:
            f.write(b"warning: new\n")
        code, out, _ = self.invoke("--since", mark.strip())
        self.assertEqual(code, 0)
        self.assertIn("Warnings: 1", out)
        self.path.write_bytes(b"replacement\n")
        self.assertEqual(self.invoke("--since", mark.strip())[0], 2)

    def test_invalid_and_limits(self):
        self.assertEqual(self.invoke()[0], 2)
        self.path.write_bytes(b"\xff")
        self.assertEqual(self.invoke()[0], 2)
        self.path.write_text("ok", encoding="utf8")
        self.assertEqual(self.invoke("--since", "bad")[0], 2)
        self.assertEqual(self.invoke("--limit", "0")[0], 2)

    def test_source_unchanged(self):
        original = b"warning: one\n"
        self.path.write_bytes(original)
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(self.path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
