"""Per-project local data outside Unity."""
import hashlib
import os
from pathlib import Path

def folder_for(root, create=True):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a project directory")
    key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()
    base = Path(__file__).resolve().parent.parent
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if base.name == "codex-economy" and (base / "history.json").is_file():
        home = base.parent
    dest = home / "project-maps" / key
    if create:
        if dest.resolve().is_relative_to(root):
            raise ValueError("Project would contain its own private map")
        dest.mkdir(parents=True, exist_ok=True)
    return dest