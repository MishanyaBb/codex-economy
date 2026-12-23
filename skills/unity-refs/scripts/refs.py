"""List direct Unity YAML references to an asset, without loading the Editor."""
import argparse
import json
import subprocess
import shutil
import os
from pathlib import Path
import re
import sys


TYPES = {".unity", ".prefab", ".asset", ".mat", ".anim", ".controller",
         ".overridecontroller", ".playable", ".mask", ".spriteatlas", ".preset",
         ".rendertexture", ".guiskin", ".physicmaterial", ".physicsmaterial2d"}
HEADER = re.compile(rb"^--- !u!\d+ &(-?\d+)")


def identify(root, value):
    if re.fullmatch("[0-9a-fA-F]{32}", value):
        return value.lower()
    asset = (root / value).resolve(strict=True)
    if not asset.is_relative_to(root) or asset.relative_to(root).parts[:1] not in (("Assets",), ("Packages",)):
        raise ValueError("Expected a path inside Assets or local Packages")
    meta = asset if asset.suffix == ".meta" else Path(str(asset) + ".meta")
    if not meta.resolve(strict=True).is_relative_to(root):
        raise ValueError("Metadata is outside the project")
    with meta.open("r", encoding="utf-8-sig") as stream:
        for line in stream:
            match = re.fullmatch(r"guid:\s*([a-fA-F0-9]{32})\s*", line)
            if match:
                return match[1].lower()
    raise ValueError("No asset GUID in metadata")


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def scan(root, guid, limit, offset):
    pattern = re.compile(rb"\bguid:\s*" + guid.encode("ascii") + rb"\b", re.I)
    found = shown = skipped = errors = files = 0

    def warn(exc):
        nonlocal errors
        errors += 1
        if errors <= 3:
            print(str(exc), file=sys.stderr)

    for base in (root / "Assets", root / "Packages"):
        if not base.is_dir():
            continue
        if linked(base):
            skipped += 1
            continue
        for folder, dirs, names in os.walk(base, onerror=warn):
            folder = Path(folder)
            kept = sorted(d for d in dirs if not linked(folder / d) and not d.startswith(".") and not d.endswith("~"))
            skipped += len(dirs) - len(kept)
            dirs[:] = kept
            for name in sorted(names):
                path = folder / name
                if path.suffix.lower() not in TYPES:
                    continue
                try:
                    if linked(path) or not path.resolve().is_relative_to(root):
                        skipped += 1
                        continue
                    with path.open("rb") as stream:
                        if not stream.read(12).removeprefix(b"\xef\xbb\xbf").startswith(b"%YAML"):
                            skipped += 1
                            continue
                        files += 1
                        stream.seek(0)
                        doc = "?"
                        for number, line in enumerate(stream, 1):
                            header = HEADER.match(line)
                            if header:
                                doc = header[1].decode("ascii")
                            if not pattern.search(line):
                                continue
                            found += 1
                            if offset < found <= offset + limit:
                                key = line[:80].split(b":", 1)[0].strip().decode("utf-8", "replace")
                                print(f"{path.relative_to(root).as_posix()}:{number} doc={doc} field={key}")
                                shown += 1
                except OSError as exc:
                    warn(exc)
    print(f"guid={guid} yaml={files} matching_lines={found} shown={shown} skipped={skipped} errors={errors}",
          file=sys.stderr)
    return 2 if errors else (0 if found else 1)


def code_candidates(root, name, limit, offset):
    if not name.isidentifier():
        raise ValueError("Expected a C# type name")
    rule = {"id": "cs-name", "language": "CSharp",
            "rule": {"kind": "identifier", "regex": "^" + name + "$"}}
    bases = [d for d in ("Assets", "Packages") if (root / d).is_dir() and not linked(root / d)]
    if not bases:
        raise ValueError("No local source folders")
    binary = shutil.which("ast-grep")
    if not binary:
        raise ValueError("ast-grep not found on PATH")
    cmd = [binary, "scan", "--inline-rules", json.dumps(rule, ensure_ascii=False),
           "--json=stream", *bases]
    count = 0
    with subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE, encoding="utf-8") as proc:
        for line in proc.stdout:
            hit = json.loads(line)
            count += 1
            if offset < count <= offset + limit:
                print(f"{hit['file']}:{hit['range']['start']['line']+1} identifier={name}")
    print(f"identifier_candidates={count} ast_exit={proc.returncode}", file=sys.stderr)
    return 2 if proc.returncode else (0 if count else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("asset", help="Asset path, .meta path or 32-digit GUID")
    ap.add_argument("--code", metavar="TYPE", help="Also match C# identifiers, including declarations")
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--offset", type=int, default=0)
    args = ap.parse_args()
    if not 1 <= args.limit <= 100 or args.offset < 0:
        ap.error("limit must be 1..100 and offset must be nonnegative")
    try:
        root = args.root.resolve(strict=True)
        if not (root / "Assets").is_dir() or not (root / "ProjectSettings/ProjectVersion.txt").is_file():
            ap.error("Expected a Unity project root")
        result = scan(root, identify(root, args.asset), args.limit, args.offset)
        if args.code:
            code = code_candidates(root, args.code, args.limit, args.offset)
            return 2 if 2 in (result, code) else min(result, code)
        return result
    except (OSError, ValueError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
