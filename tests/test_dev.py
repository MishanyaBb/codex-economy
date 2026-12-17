import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "eco_dev.py"


class DevTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        self.home = self.base / "home"
        self.home.mkdir()

    def write(self, name, content=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_cli(self, *args):
        env = os.environ.copy()
        env.update(CODEX_HOME=str(self.home / "separate"), HOME=str(self.home),
                   USERPROFILE=str(self.home))
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(CLI), *map(str, args)],
                              env=env, capture_output=True, text=True, encoding="utf-8")

    def test_profile_and_ignored_directories(self):
        self.write("Library/hidden.bsl")
        self.write(".git/ProjectSettings/ProjectVersion.txt")
        result = self.run_cli("profile", self.root)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "general"))
        self.write("ProjectSettings/ProjectVersion.txt")
        self.write("src/Module.bsl")
        result = self.run_cli("profile", self.root)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "1c unity"))

    def test_xml(self):
        path = self.write("metadata.xml", "<root><item /></root>")
        result = self.run_cli("xml", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("invalid=0", result.stdout)
        path.write_text("<root>", encoding="utf-8")
        result = self.run_cli("xml", path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid=1", result.stdout)

    def test_scene_search_and_id(self):
        path = self.write("scene.unity", "%YAML 1.1\n--- !u!1 &123\nGameObject:\n  m_Name: Camera\n--- !u!1 &456\nGameObject:\n  m_Name: Light\n")
        result = self.run_cli("scene", path, "--name", "camera")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("123 Camera", result.stdout)
        self.assertNotIn("Light", result.stdout)
        result = self.run_cli("scene", path, "--id", "456")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Light", result.stdout)
        self.assertNotIn("Camera", result.stdout)
        self.assertNotEqual(self.run_cli("scene", path, "--id", "999").returncode, 0)

    def test_memory_init_preserves_existing_content(self):
        result = self.run_cli("memory", self.root, "--init")
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = Path(result.stdout.strip())
        self.assertTrue(folder.resolve().is_relative_to((self.home / "separate").resolve()))
        architecture = folder / "architecture.md"
        architecture.write_text("Existing notes\n", encoding="utf-8")
        result = self.run_cli("memory", self.root, "--init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(architecture.read_text(encoding="utf-8"), "Existing notes\n")
        self.assertEqual({p.stem for p in folder.glob("*.md")},
                         {"architecture", "decisions", "mechanics", "issues", "verification"})


if __name__ == "__main__":
    unittest.main()
