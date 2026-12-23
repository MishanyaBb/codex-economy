import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="проверка проекта ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "custom home"
        self.home.mkdir()
        self.agents = self.home / "AGENTS.md"
        self.hooks = self.home / "hooks.json"
        self.base = self.home / "codex-economy"
        self.rtk = self.root / "app/rtk/config.toml"
        self.rtk.parent.mkdir(parents=True)
        # Only presence on PATH is checked. No executable is run by the installer.
        fake = self.root / ("rtk.exe" if os.name == "nt" else "rtk")
        fake.touch()
        fake.chmod(0o755)
        self.env = dict(os.environ, CODEX_HOME=str(self.home), APPDATA=str(self.root / "app"),
                        PATH=str(self.root) + os.pathsep + os.environ["PATH"])

    def cli(self, *args, success=True):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "economy.py"), "--host", "codex", *args],
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode == 0, success, p.stderr + p.stdout)
        return p.stdout

    def test_clean(self):
        self.cli("install")
        self.assertEqual(list(self.home.iterdir()), [])
        self.cli("install", "--apply")
        self.assertEqual((self.base / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        self.assertFalse((self.base / "profiles/unity.md").exists())
        self.assertIn("scripts", self.agents.read_text("utf8"))
        self.assertFalse(self.hooks.exists())
        self.cli("uninstall", "--apply")
        self.assertFalse(self.agents.exists())
        self.assertFalse((self.base / "LICENSE").exists())
        self.assertFalse((self.base / "history.json").exists())

    def test_existing_settings(self):
        files = {self.agents: "Мои правила\r\n".encode("utf-8-sig"),
                 self.hooks: b'{"hooks":{"PreToolUse":[{"matcher":"Other","hooks":[]}]}}',
                 self.rtk: b"[tracking]\r\nenabled=false\r\n"}
        for path, value in files.items():
            path.write_bytes(value)
        self.cli("install", "--rtk", "--profiles", "unity", "--apply")
        self.assertTrue(self.agents.read_bytes().startswith(files[self.agents]))
        self.assertEqual(len(json.loads(self.hooks.read_bytes())["hooks"]["PreToolUse"]), 2)
        cfg = tomllib.loads(self.rtk.read_text("utf8"))
        self.assertFalse(cfg["tracking"]["enabled"])
        self.assertIn("ls", cfg["hooks"]["exclude_commands"])
        self.assertIn("Already up to date", self.cli("install", "--apply"))
        self.cli("update", "--profiles", "1c", "--apply")
        self.assertTrue((self.base / "profiles/1c.md").exists())
        self.assertFalse((self.base / "profiles/unity.md").exists())
        self.cli("restore", "--apply")
        self.assertTrue((self.base / "profiles/unity.md").exists())
        self.assertFalse((self.base / "profiles/1c.md").exists())
        self.cli("uninstall", "--apply")
        for path, value in files.items():
            self.assertEqual(value, path.read_bytes())

    def test_keep_edits(self):
        self.cli("install", "--apply")
        self.agents.write_bytes(b"Local changes")
        for action in ("update", "restore", "uninstall"):
            self.cli(action, "--apply", success=False)
            self.assertEqual(self.agents.read_bytes(), b"Local changes")

    def test_conflicts_before_writes(self):
        self.hooks.write_bytes(b"{")
        self.cli("install", "--rtk", "--apply", success=False)
        self.assertFalse(self.base.exists())
        self.hooks.unlink()
        self.rtk.write_bytes(b"[hooks]\nexclude_commands=['keep']")
        self.cli("install", "--rtk", "--apply", success=False)
        self.assertFalse(self.agents.exists())
        self.assertFalse(self.hooks.exists())
        self.assertIn(b"keep", self.rtk.read_bytes())

    def test_uninstall_multiple(self):
        self.cli("install", "--apply")
        self.cli("update", "--rtk", "--profiles", "unity", "1c", "--apply")
        self.cli("uninstall", "--apply")
        for path in (self.agents, self.rtk, self.hooks, self.base / "profiles/unity.md"):
            self.assertFalse(path.exists())

    def test_codex_bundle(self):
        server = self.root / "server.mjs"
        server.touch()
        server.with_name("hook.mjs").touch()
        (self.root / ("node.exe" if os.name == "nt" else "node")).touch(mode=0o755)
        args = ("--profiles", "unity", "--rtk", "--context-mode", str(server), "--apply")
        self.cli("install", *args)
        self.assertIn("Already up to date", self.cli("update", *args))
        self.assertEqual(len(json.loads(self.hooks.read_bytes())["hooks"]["PreToolUse"]), 2)
        self.assertEqual(len(list(self.home.glob("skills/*/SKILL.md"))), 5)
        subprocess.run([sys.executable, "-B", str(self.base/"scripts/eco_dev.py"), "--help"],
                       env=self.env, capture_output=True, check=True)
        self.cli("uninstall", "--apply")
        self.assertFalse(self.hooks.exists())
        self.assertFalse(list(self.home.glob("skills/*/SKILL.md")))

    def test_existing_skill(self):
        skill = self.home / "skills/unity-map/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_bytes(b"personal")
        self.cli("install", "--profiles", "unity", "--apply", success=False)
        self.assertFalse(self.agents.exists())
        self.assertEqual(skill.read_bytes(), b"personal")
