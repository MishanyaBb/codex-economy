"""Local Codex helpers. All paths are explicit; only memory writes outside scratch space."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


BASE = Path(__file__).resolve().parent
HEADER = re.compile(r"^--- !u!(\d+) &(-?\d+)")


def scene(args):
    """Stream Unity YAML. Return a bounded index, or a single requested document."""
    found = shown = 0
    current = None
    with args.path.open(encoding="utf-8-sig") as stream:
        if not stream.readline().startswith("%YAML"):
            raise ValueError("Expected Unity text serialization. Use the connected Editor for binary assets.")
        for number, line in enumerate(stream, 2):
            match = HEADER.match(line)
            if match:
                if current and args.id == current[1]:
                    break
                current = match.groups()
                start = number
            if not current:
                continue
            if args.id:
                if current[1] == args.id:
                    found += 1
                    if args.offset < found <= args.offset + args.limit:
                        print(line, end="")
                        shown += 1
                continue
            if line.startswith("  m_Name: ") and line[10:].strip():
                name = line[10:].strip()
                if name.startswith('"'):
                    try:
                        name = json.loads(name)
                    except ValueError:
                        pass
                if args.name.casefold() not in name.casefold():
                    continue
                found += 1
                if args.offset < found <= args.offset + args.limit:
                    print(f"{start} {current[1]} {name}")
                    shown += 1
    print(f"shown={shown} total={found} unit={'lines' if args.id else 'named records'}", file=sys.stderr)
    return 0 if found else 1


def memory(args):
    root = args.path
    if not root.is_dir():
        raise ValueError("Expected a project directory")
    key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if BASE.parent.name == "codex-economy" and (BASE.parent / "history.json").is_file():
        home = BASE.parent.parent
    folder = home / "project-maps" / key
    if args.init:
        if folder.resolve().is_relative_to(root):
            raise ValueError("Project would contain its own private map")
        folder.mkdir(parents=True, exist_ok=True)
        for topic in ("architecture", "decisions", "mechanics", "issues", "verification"):
            try:
                with (folder / (topic + ".md")).open("x", encoding="utf-8") as stream:
                    stream.write("# " + topic.capitalize() + "\n")
            except FileExistsError:
                pass
    print(folder)


def pipeline(root, group, action, *options):
    cmd = ["unity", "command", group, action, "--project-path", str(root),
           "--caller", "plugin", "--skill", "unity-pipeline", "--format", "json"]
    if options:
        cmd.extend(["--", *options])
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=150)
    if result.returncode:
        raise ValueError(f"{group} {action} ({result.returncode}): " + (result.stderr + result.stdout)[:1500])
    if not result.stdout.strip():
        return []
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        # Pipeline 1.1 also streams one JSON record per result.
        return [json.loads(row) for row in result.stdout.splitlines() if row.strip()]
    if isinstance(data, dict) and "success" in data and "command" in data:
        for notice in data.get("notifications", []):
            print(notice["message"], file=sys.stderr)
        if not data["success"]:
            raise ValueError(str(data.get("errors")))
        data = data["data"]["result"]
    return data


def verify(args):
    root = args.path
    state = pipeline(root, "editor", "status")
    if state.get("playMode") != "stopped" or state.get("compiling") or state.get("domainReloadInProgress"):
        raise ValueError("Wait for Edit Mode and idle compilation before verifying.")
    if state.get("sceneDirty") and args.filter:
        raise ValueError("Unsaved scene. Run checks without --filter or finish your scene edits first.")
    start = pipeline(root, "script", "recompile")
    deadline = time.monotonic() + 150
    current = start
    while current.get("status") not in ("completed", "up_to_date"):
        if current.get("failed") or current.get("status") in ("failed", "superseded", "idle"):
            raise ValueError(str(current)[:1200])
        if time.monotonic() > deadline:
            raise ValueError("Compilation timeout")
        time.sleep(2)
        try:
            current = pipeline(root, "script", "recompile_status")
        except ValueError:
            # The endpoint briefly disappears on a domain reload.
            if time.monotonic() > deadline:
                raise
            continue
        if start.get("id") and current.get("id") != start["id"]:
            raise ValueError("Compilation changed; check the current Editor status.")
    if current.get("failed") or current.get("compilationFailed"):
        raise ValueError(str(current)[:1200])
    print("Editor compilation:", current["status"])
    failed = analyze(args)
    if args.filter:
        rows = pipeline(root, "test", "run", "--mode", "editor", "--filter", args.filter, "--timeout", "120")
        if isinstance(rows, dict):
            rows = rows.get("results", [rows])
        if not rows:
            raise ValueError("No matching EditMode tests")
        failures = [item for item in rows if item.get("status") != "Passed"]
        print(f"EditMode: {len(rows) - len(failures)}/{len(rows)} passed")
        for item in failures[:5]:
            print(str(item)[:500])
        failed |= bool(failures)
    status = pipeline(root, "console", "status")
    truth = status.get("groundTruth")
    if not truth or truth.get("compiling") or truth.get("compilationFailed") or truth.get("consoleErrors") != 0:
        raise ValueError("Inspect Unity console: " + str(status)[:800])
    print("Console: 0 errors,", truth.get("consoleWarnings"), "warnings")
    return int(failed)


def assemblies(root, target):
    bee = root / "Library" / "Bee" / "artifacts"
    seen = set()
    files = sorted(bee.glob("*E*.dag/*.rsp"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for rsp in files:
        if rsp.name in seen or rsp.name.endswith(".mvfrm.rsp"):
            continue
        lines = rsp.read_text(encoding="utf-8-sig").splitlines()
        if "-define:UNITY_EDITOR" not in lines:
            continue
        seen.add(rsp.name)
        sources = [line.strip('"') for line in lines if line.strip('"').endswith(".cs")]
        own = [root / name for name in sources if name.startswith(("Assets/", "Assets\\"))]
        if not own or target and not any(p.resolve() == target for p in own):
            continue
        yield rsp, lines, sources


def analyze(args):
    root = args.path
    target = (root / args.file).resolve() if args.file else None
    sdk = Path(os.environ.get("ECO_DOTNET_SDK") or (BASE / "sdk.txt").read_text(encoding="utf-8-sig").strip())
    compiler = sdk / "Roslyn" / "bincore" / "csc.dll"
    runner = sdk.parents[1] / "dotnet.exe"
    analyzer = Path(os.environ.get("ECO_UNITY_ANALYZER") or BASE / "Microsoft.Unity.Analyzers.dll")
    if not all(p.is_file() for p in (runner, compiler, analyzer)):
        raise ValueError("SDK or analyzer unavailable; verify sdk.txt and the installed Unity Editor")
    checks = list(assemblies(root, target))
    if not checks:
        raise ValueError("No matching Editor compilation data. Compile this project in Unity first.")
    failed = False
    with tempfile.TemporaryDirectory(prefix="eco-analyze-") as tmp:
        for rsp, lines, sources in checks:
            # Use only references, symbols and compiler dialect from Bee. Never replay
            # project analyzers, output paths or arbitrary compiler options.
            flags = ["-nologo", "-nostdlib+", "-target:library", "-utf8output", "-preferreduilang:en-US"]
            flags.extend(line for line in lines if re.fullmatch(
                r'[-/](?:r:"[^"]+"|define:[\w.;,=]+|langversion:[\w.]+|unsafe[+-]|nullable:\w+)', line))
            for name in sources:
                path = (root / name).resolve()
                if not path.is_relative_to(root) or '"' in name:
                    raise ValueError(f"Unexpected source outside project: {name}")
                flags.append(f'"{path}"')
            flags += [f'-analyzer:"{analyzer}"', f'-out:"{tmp}/{rsp.stem}.dll"',
                      f'-errorlog:"{tmp}/result.json",version=2.1']
            response = Path(tmp) / "check.rsp"
            response.write_text("\n".join(flags), encoding="utf-8-sig")
            report = Path(tmp) / "result.json"
            report.unlink(missing_ok=True)
            check = subprocess.run([runner, compiler, "-noconfig", "@"+str(response)],
                                   cwd=root, capture_output=True, encoding="utf-8", errors="replace")
            if not report.exists():
                raise ValueError((check.stdout + check.stderr)[:1000])
            results = json.loads(report.read_text(encoding="utf-8-sig"))["runs"][0]["results"]
            missing = [r for r in results if r["ruleId"] == "CS0006"]
            if missing:
                print(f"{rsp.stem}: {len(missing)} missing references. Recompile in the matching Editor.")
                print(missing[0]["message"]["text"])
                failed = True
                continue
            issues = [r for r in results if r["ruleId"].startswith(("UNT","AD","CS8032","CS9057"))
                      or r.get("level") == "error"]
            print(f"{rsp.stem}: {len(sources)} sources, {len(issues)} diagnostics, csc={check.returncode}")
            for r in issues:
                location = (r.get("locations") or [{}])[0].get("physicalLocation", {})
                file = location.get("artifactLocation", {}).get("uri", "")
                row = location.get("region", {}).get("startLine", "")
                print(file, row, r["ruleId"], r["message"]["text"])
            failed |= bool(check.returncode or any(not r["ruleId"].startswith("UNT") for r in issues))
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for operation in (scene, memory, analyze, verify):
        sub = commands.add_parser(operation.__name__)
        sub.add_argument("path", type=Path)
        sub.set_defaults(run=operation)
        if operation is scene:
            selector = sub.add_mutually_exclusive_group()
            selector.add_argument("--id")
            selector.add_argument("--name", default="")
            sub.add_argument("--limit", type=int, default=40)
            sub.add_argument("--offset", type=int, default=0)
        elif operation is memory:
            sub.add_argument("--init", action="store_true")
        else:
            sub.add_argument("--file", help="Project-relative .cs file to select an assembly")
            if operation is verify:
                sub.add_argument("--filter", help="Run matching EditMode tests")
    from eco_profiles import profile, bsl, xml
    for op in (profile,bsl,xml):
        sub=commands.add_parser(op.__name__)
        sub.add_argument("path",type=Path)
        if op is bsl: sub.add_argument("--config")
        sub.set_defaults(run=op)
    args = parser.parse_args()
    args.path = args.path.resolve(strict=True)
    return args.run(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
