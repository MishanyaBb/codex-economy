import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import eco_handoff


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        self.store = self.base / "store"
        fake = types.ModuleType("eco_store")
        fake.folder_for = lambda root: self.store
        self.patch = patch.dict(sys.modules, {"eco_store": fake})
        self.patch.start()
        self.addCleanup(self.patch.stop)
        parser = argparse.ArgumentParser()
        eco_handoff.register(parser.add_subparsers(required=True))
        self.parser = parser

    def invoke(self, *args, note=None):
        argv = ["handoff", str(self.root), *args]
        if note is not None:
            inp = self.base / "input.json"
            inp.write_text(json.dumps(note), encoding="utf8")
            argv.extend(["--input", str(inp)])
        parsed = self.parser.parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = parsed.run(parsed)
        return code, out.getvalue(), err.getvalue()

    def test_round_trip_and_stale(self):
        p = self.root / "a.cs"
        p.write_text("before", encoding="utf8")
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(self.invoke("--save", note={"goal": "Задача", "next": "Test", "files": ["a.cs"]})[0], 0)
        code, out, _ = self.invoke()
        self.assertEqual(code, 0)
        self.assertIn("Задача", out)
        self.assertNotIn("WARNING", out)
        p.write_text("after", encoding="utf8")
        self.assertIn("WARNING", self.invoke()[1])

    def test_invalid_preserves_previous(self):
        self.assertEqual(self.invoke("--save", note={"goal": "G", "next": "N"})[0], 0)
        dest = self.store / "handoff.md"
        before = dest.read_bytes()
        for note in ({"goal": "G"}, {"goal": "G", "next": "N", "extra": "x"},
                     {"goal": "api_key=secretvalue", "next": "N"},
                     {"goal": "G", "next": "N", "files": ["../outside"]},
                     {"goal": "G", "next": "N", "files": ["/outside"]}):
            self.assertEqual(self.invoke("--save", note=note)[0], 2)
            self.assertEqual(dest.read_bytes(), before)

    def test_input_requires_save(self):
        self.assertEqual(self.invoke(note={"goal": "G", "next": "N"})[0], 2)

    def test_missing_file_creation_is_stale(self):
        self.assertEqual(self.invoke("--save", note={"goal": "G", "next": "N", "files": "new.cs"})[0], 0)
        (self.root / "new.cs").touch()
        self.assertIn("WARNING", self.invoke()[1])


if __name__ == "__main__":
    unittest.main()
