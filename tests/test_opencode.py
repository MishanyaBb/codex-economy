import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OpenCodeInstallation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="opencode test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "codex"
        self.config = self.root / "custom"
        self.home.mkdir()
        self.config.mkdir()
        self.agents = self.config / "AGENTS.md"
        self.plugin = self.config / "plugins/codex-economy.js"
        self.base = self.config / "codex-economy"
        self.rtk = self.root / "app/rtk/config.toml"
        self.rtk.parent.mkdir(parents=True)
        self.rtk.write_bytes(b"[tracking]\nenabled=false\n")
        fake = self.root / ("rtk.exe" if os.name == "nt" else "rtk")
        fake.touch()
        fake.chmod(0o755)
        self.env = dict(os.environ, CODEX_HOME=str(self.home),
                        APPDATA=str(self.root / "app"),
                        XDG_CONFIG_HOME=str(self.root / "xdg"),
                        OPENCODE_CONFIG_DIR=str(self.config),
                        PATH=str(self.root) + os.pathsep + os.environ["PATH"])

    def cli(self, *args, success=True, host="opencode"):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "economy.py"),
                            args[0], "--host", host, *args[1:]],
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode == 0, success, p.stderr + p.stdout)
        return p.stdout

    def test_lifecycle(self):
        original = "Existing rules\r\n".encode("utf-8-sig")
        self.agents.write_bytes(original)
        self.cli("install", "--profiles", "unity", "1c", "--rtk")
        self.assertEqual(self.agents.read_bytes(), original)
        self.assertFalse(self.plugin.exists())
        self.cli("install", "--profiles", "unity", "1c", "--rtk", "--apply")
        self.assertTrue(self.agents.read_bytes().startswith(original))
        self.assertTrue(self.plugin.exists())
        self.assertIn("ctx.tool.transform", self.plugin.read_text("utf8"))
        self.assertEqual(len(list(self.config.glob("skills/*/SKILL.md"))), 5)
        self.assertTrue((self.base / "profiles/unity-live.md").exists())
        self.assertTrue((self.base / "scripts/eco_dev.py").exists())
        result = subprocess.check_output([sys.executable, "-B", "-X", "utf8",
                                          str(self.base / "scripts/eco_dev.py"), "memory",
                                          str(self.home), "--init"],
                                         env=self.env, encoding="utf-8")
        self.assertTrue(Path(result.strip()).is_relative_to(self.config / "project-maps"))
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(self.rtk.read_bytes(), b"[tracking]\nenabled=false\n")
        self.cli("status")
        self.assertIn("Already up to date", self.cli("install", "--apply"))
        self.cli("update", "--profiles", "1c", "--apply")
        self.assertTrue((self.base / "profiles/1c.md").exists())
        self.assertFalse((self.config / "skills/unity-map/SKILL.md").exists())
        self.assertTrue((self.config / "skills/codex-handoff/SKILL.md").exists())
        self.cli("restore", "--apply")
        self.assertTrue((self.base / "profiles/unity.md").exists())
        self.cli("uninstall", "--apply")
        self.assertEqual(self.agents.read_bytes(), original)
        self.assertFalse(self.plugin.exists())
        self.assertEqual(self.rtk.read_bytes(), b"[tracking]\nenabled=false\n")

    def test_unmanaged_plugin_conflict(self):
        self.plugin.parent.mkdir()
        self.plugin.write_bytes(b"// personal plugin")
        self.cli("install", "--rtk", "--apply", success=False)
        self.assertEqual(self.plugin.read_bytes(), b"// personal plugin")
        self.assertFalse(self.agents.exists())

    def test_auto_detection(self):
        self.env.pop("CODEX_THREAD_ID", None)
        self.assertIn("Host: opencode", self.cli("status", host="auto"))
        self.env["CODEX_THREAD_ID"] = "synthetic"
        self.cli("install", "--apply", success=False, host="auto")
        self.assertFalse(self.agents.exists())
        self.env.pop("OPENCODE_CONFIG_DIR")
        self.env.pop("OPENCODE", None)
        self.assertIn("Host: codex", self.cli("status", host="auto"))
        self.cli("install", "--apply")
        self.assertTrue((self.root / "xdg/opencode/AGENTS.md").exists())

    def test_mcp_and_model_options(self):
        for executable in ("serena", "node"):
            fake = self.root / (executable + (".exe" if os.name == "nt" else ""))
            fake.touch()
            fake.chmod(0o755)
        server = self.root / "server.mjs"
        server.touch()
        personal = self.config / "opencode.jsonc"
        personal.write_bytes(b'{ /* existing settings */ }')
        self.cli("install", "--apply", "--helper-model", "bad\nmodel: x", success=False)
        self.cli("install", "--apply", "--serena", "--context-mode", str(server),
                 "--helper-model", "example/my-model", "--rtk")
        agent = self.config / "agents/economy-helper.md"
        self.assertIn("model: example/my-model", agent.read_text("utf8"))
        before = self.plugin.read_bytes()
        self.assertIn(b"server.mjs", before)
        self.assertIn(b"start-mcp-server", before)
        self.cli("update", "--reset-integrations", "--apply")
        self.assertNotIn(b"server.mjs", self.plugin.read_bytes())
        self.assertNotIn("example/my-model", agent.read_text("utf8"))
        self.cli("restore", "--apply")
        self.assertEqual(before, self.plugin.read_bytes())
        self.assertEqual(personal.read_bytes(), b'{ /* existing settings */ }')

    def test_coexistence_and_local_edits(self):
        self.cli("install", "--apply", host="codex")
        codex_agents = (self.home / "AGENTS.md").read_bytes()
        self.cli("install", "--apply")
        self.plugin.write_bytes(b"// local changes")
        for action in ("update", "restore", "uninstall"):
            self.cli(action, "--apply", success=False)
            self.assertEqual(self.plugin.read_bytes(), b"// local changes")
        self.assertEqual((self.home / "AGENTS.md").read_bytes(), codex_agents)
        self.cli("uninstall", "--apply", host="codex")
        self.assertEqual(self.plugin.read_bytes(), b"// local changes")

    def test_plugin_migration(self):
        self.cli("install", "--opencode-v1", "--apply")
        legacy = self.plugin.read_bytes()
        self.assertIn(b"client.session.messages", legacy)
        self.cli("update", "--apply")
        self.assertEqual(legacy, self.plugin.read_bytes())
        self.cli("update", "--no-opencode-v1", "--apply")
        self.assertIn(b"ctx.session.get", self.plugin.read_bytes())
        self.cli("restore", "--apply")
        self.assertEqual(legacy, self.plugin.read_bytes())
