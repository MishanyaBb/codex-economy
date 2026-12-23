"""Small, validated handoff notes stored in the project memory folder."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

KEYS = ("goal", "done", "files", "decisions", "checks", "issues", "next")
SECRET = re.compile(
    r"(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-[A-Za-z0-9_-]{16,}|"
    r"gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|"
    r"AKIA[A-Z0-9]{16})\b|\b(?:password|passwd|api[_ -]?key|"
    r"access[_ -]?token|secret|authorization)\s*[:=]\s*\S+|\bBearer\s+\S+)"
)


def register(commands):
    sub = commands.add_parser("handoff", help="Read or save a short project handoff")
    sub.add_argument("path", type=Path)
    sub.add_argument("--save", action="store_true")
    sub.add_argument("--input", type=Path)
    sub.set_defaults(run=run)


def validate(obj):
    if not isinstance(obj, dict) or set(obj) - set(KEYS):
        raise ValueError("expected an object with supported keys")
    result = {}
    total = 0
    for key in KEYS:
        value = obj.get(key, [])
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list) or len(value) > 30:
            raise ValueError("invalid list for " + key)
        items = []
        for item in value:
            if not isinstance(item, str) or not item.strip() or len(item) > 500:
                raise ValueError("invalid text for " + key)
            if any(not c.isprintable() for c in item) or SECRET.search(item):
                raise ValueError("control characters or possible secret in " + key)
            items.append(item.strip())
            total += len(item)
        result[key] = items
    if not result["goal"] or not result["next"] or total > 8000:
        raise ValueError("goal and next are required; maximum total text is 8000 characters")
    return result


def file_path(root, name):
    p = Path(name)
    if p.is_absolute() or ".." in p.parts or ":" in name:
        raise ValueError("files must be relative paths inside root")
    resolved = (root / p).resolve()
    if not resolved.is_relative_to(root) or resolved == root:
        raise ValueError("files must be inside root")
    return resolved


def fingerprint(path):
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def render(note, hashes):
    lines = ["# Project handoff", "", "<!-- eco-handoff-v1 " + json.dumps(hashes, ensure_ascii=True, sort_keys=True) + " -->", ""]
    for key in KEYS:
        if note[key]:
            lines.extend(["## " + key, "", *("- " + x for x in note[key]), ""])
    return "\n".join(lines)


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".handoff-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def run(args):
    from eco_store import folder_for

    try:
        if args.input and not args.save:
            raise ValueError("--input requires --save")
        root = args.path.resolve()
        if not root.is_dir():
            raise ValueError("root directory does not exist")
        if args.save:
            if args.input:
                with args.input.open("rb") as f:
                    raw = f.read(20001)
            else:
                raw = sys.stdin.buffer.read(20001)
            if len(raw) > 20000:
                raise ValueError("input too large")
            note = validate(json.loads(raw.decode("utf-8-sig")))
            hashes = {}
            for name in note["files"]:
                p = file_path(root, name)
                hashes[name] = fingerprint(p)
            dest = folder_for(root) / "handoff.md"
            atomic_write(dest, render(note, hashes))
            print("Handoff saved.")
        else:
            dest = folder_for(root) / "handoff.md"
            if not dest.exists():
                print("No handoff saved.")
                return 0
            text = dest.read_text(encoding="utf-8")
            match = re.search(r"^<!-- eco-handoff-v1 (.+) -->$", text, re.M)
            if not match:
                raise ValueError("invalid handoff metadata")
            hashes = json.loads(match.group(1))
            if not isinstance(hashes, dict):
                raise ValueError("invalid handoff metadata")
            stale = []
            for name, old in hashes.items():
                if fingerprint(file_path(root, name)) != old:
                    stale.append(name)
            print(text[:match.start()].rstrip() + "\n" + text[match.end():].lstrip())
            if stale:
                print("WARNING: tracked files changed: " + ", ".join(stale))
        return 0
    except (OSError, ValueError, TypeError, UnicodeError) as exc:
        # Avoid echoing untrusted input or secret values.
        print("handoff: invalid input or file operation failed (" + type(exc).__name__ + ")", file=sys.stderr)
        return 2
