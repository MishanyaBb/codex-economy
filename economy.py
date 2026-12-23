"""Codex Economy for Windows. Python 3.12+. Run without arguments to inspect."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile
import tomllib
import uuid

SRC = Path(__file__).resolve().parent
CODEX = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").resolve()
XDG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
OPEN = Path(os.environ.get("OPENCODE_CONFIG_DIR") or XDG / "opencode").resolve()
RTK = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "rtk/config.toml"
BEGIN, END = "<!-- Codex Economy begin -->", "<!-- Codex Economy end -->"
SKILLS = ("codex-handoff", "unity-check", "unity-map", "unity-log", "unity-refs")
SHARED = ("profiles/unity-live.md",) + tuple(
    f"skills/{name}/{file}" for name in SKILLS for file in ("SKILL.md", "agents/openai.yaml")) + ("skills/unity-refs/scripts/refs.py",)
CODEX_FILES = ("codex_meter.py", "Run-Codex-Meter.cmd",
               "check-unity-economy.py", "Check-Unity-Economy.cmd")
FILES = ("scripts/eco_store.py", "scripts/eco_log.py", "scripts/eco_map.py",
         "scripts/eco_verify.py", "scripts/eco_handoff.py","scripts/eco_dev.py", "scripts/eco_profiles.py", "profiles/general.md",
         "profiles/unity.md", "profiles/1c.md", "economy-check.md", "usage.md", "INSTALL.md", "VERSION", "LICENSE")


def executable(name):
    path = shutil.which(name)
    if not path and name == "opencode" and os.environ.get("LOCALAPPDATA"):
        desktop = Path(os.environ["LOCALAPPDATA"]) / "Programs/ai.opencode.desktop/opencode-cli.exe"
        if desktop.is_file():
            return str(desktop)
    return path


def detect_host(host):
    if host != "auto":
        return host
    if os.environ.get("OPENCODE") or os.environ.get("OPENCODE_CONFIG_DIR"):
        if os.environ.get("CODEX_THREAD_ID"):
            raise ValueError("Both hosts detected. Pass --host codex or --host opencode")
        return "opencode"
    if os.environ.get("CODEX_THREAD_ID"):
        return "codex"
    available = [h for h in ("codex", "opencode") if executable(h)]
    if len(available) == 1:
        return available[0]
    raise ValueError("Specify --host codex or --host opencode")


def read(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"Link refused: {path}")
    return path.read_bytes() if path.exists() else None


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def write(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.close()
            temp.replace(path)
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def quote(path):
    return "'" + str(path).replace("'", "''") + "'"


def make_rules(old, profiles, managed, base, source):
    script = base / "scripts/eco_dev.py"
    cli = f"& {quote(sys.executable)} -B -X utf8 {quote(script)}"
    bash = shlex.join([Path(sys.executable).as_posix(), "-B", "-X", "utf8", script.as_posix()])
    rules = (source / "rules.md").read_text("utf-8").strip()
    rules = rules.replace("@BASE@", str(base)).replace("@CLI@", cli).replace("@PROFILES@", profiles)
    rules = rules.replace("@BASHCLI@", bash)
    block = BEGIN + "\n" + rules + "\n" + END + "\n"
    text = (old or b"").decode("utf-8")
    if BEGIN in text or END in text:
        if not managed or text.count(BEGIN) != 1 or text.count(END) != 1 or text.index(END) < text.index(BEGIN):
            raise ValueError("Ambiguous AGENTS.md markers")
        return (text[:text.index(BEGIN)] + block.rstrip() + text.split(END)[1]).encode()
    return ((old or b"") + (b"\n\n" if old else b"") + block.encode())


def plan_rtk(old):
    template = (SRC / "rtk.toml").read_bytes()
    config = old["rtk"] or b""
    parsed = tomllib.loads(config.decode("utf-8-sig"))
    required = tomllib.loads(template.decode())["hooks"]["exclude_commands"]
    if "hooks" not in parsed:
        config += b"\n" + template
        tomllib.loads(config.decode("utf-8-sig"))
    elif not set(required).issubset(parsed["hooks"].get("exclude_commands", [])):
        raise ValueError("Merge the exclusions from rtk.toml into existing [hooks] first, or omit --rtk")
    raw = old["hooks"]
    data = json.loads(raw) if raw is not None else {}
    entries = data.setdefault("hooks", {}).setdefault("PreToolUse", [])
    hook = {"type": "command", "command": "rtk hook codex"}
    if not any(e.get("matcher") == "Bash" and hook in e.get("hooks", []) for e in entries):
        if any("rtk hook codex" in str(e) for e in entries):
            raise ValueError("Existing custom RTK hook. Review it separately.")
        entries.append({"matcher": "Bash", "hooks": [hook]})
        raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    return {"rtk": config, "hooks": raw}


def context_hooks(raw, server):
    hook = Path(server).resolve(strict=True).with_name("hook.mjs")
    if not hook.is_file() or not shutil.which("node"):
        raise ValueError("Context Mode requires Node and hook.mjs beside server.mjs")
    data = json.loads(raw.decode("utf-8-sig")) if raw else {}
    command = f'node "{hook}" --agent codex'
    changed = False
    for event in ("PreToolUse", "PostToolUse", "SessionStart", "UserPromptSubmit"):
        rows = data.setdefault("hooks", {}).setdefault(event, [])
        row = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
        if event.endswith("ToolUse"):
            row["matcher"] = "^(Bash|apply_patch|mcp__context_mode__ctx_.*)$"
        matches = [item for item in rows if "hook.mjs" in str(item)]
        if matches and matches != [row]:
            raise ValueError("Review existing Context Mode hooks before installing")
        if not matches:
            rows.append(row)
            changed = True
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode() if changed else raw


def opencode_options(args, previous, rtk):
    options = previous.get("opencode", {}).copy()
    options["legacy"] = previous.get("opencode", {}).get("legacy", False) if args.opencode_v1 is None else args.opencode_v1
    options["rtk"] = shutil.which("rtk") if rtk else None
    mcp = options.setdefault("mcp", {}).copy()
    options["mcp"] = mcp
    if args.reset_integrations:
        mcp.clear()
        options.pop("model", None)
    if args.serena:
        exe = shutil.which("serena")
        if not exe:
            raise ValueError("Install Serena first or omit --serena")
        mcp["serena"] = [exe, "start-mcp-server", "--context", "ide",
                         "--mode", "no-onboarding", "--mode", "no-memories", "--enable-web-dashboard", "false"]
    if args.context_mode:
        node = shutil.which("node")
        server = args.context_mode.resolve(strict=True)
        if not node or not server.is_file() or server.name != "server.mjs":
            raise ValueError("Expected Node.js and a trusted Context Mode server.mjs")
        mcp["context_mode"] = [node, str(server), "--agent", "opencode"]
    if args.helper_model:
        if not re.fullmatch(r"[\w.-]+/[\w./:-]+", args.helper_model):
            raise ValueError("Use a provider/model ID from opencode models")
        options["model"] = args.helper_model
    return options


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="status",
                        choices=["status", "install", "update", "restore", "uninstall"])
    parser.add_argument("--profiles", nargs="+", choices=["general", "1c", "unity"])
    parser.add_argument("--host", choices=["auto", "codex", "opencode"], default="auto")
    parser.add_argument("--serena", action="store_true", help="OpenCode: enable installed Serena MCP")
    parser.add_argument("--context-mode", type=Path, metavar="SERVER.MJS", help="OpenCode MCP or Codex hooks for a registered Context Mode server")
    parser.add_argument("--helper-model", help="OpenCode: optional provider/model for economy-helper")
    parser.add_argument("--opencode-v1", action=argparse.BooleanOptionalAction, default=None, help="Use legacy OpenCode 1.x plugin")
    parser.add_argument("--rtk", action="store_true", help="Enable RTK through the selected host")
    parser.add_argument("--reset-integrations", action="store_true",
                        help="OpenCode: reset RTK, MCP and helper model before applying selected options")
    parser.add_argument("--apply", action="store_true", help="Write changes. Default is preview.")
    args = parser.parse_args()
    host = detect_host(args.host)
    oc = host == "opencode"
    HOME = OPEN if oc else CODEX
    if OPEN == CODEX:
        raise ValueError("OpenCode and Codex must use separate configuration directories")
    BASE = HOME / "codex-economy"
    STATE = BASE / "history.json"
    PATHS = {key: BASE / key for key in FILES}
    PATHS.update({k: (HOME if k.startswith("skills/") else BASE) / k for k in SHARED})
    PATHS["agents"] = HOME / "AGENTS.md"
    if oc:
        PATHS.update(plugin=HOME / "plugins/codex-economy.js", helper=HOME / "agents/economy-helper.md")
    else:
        PATHS.update({key: (HOME if key.startswith("skills/") else BASE) / key for key in CODEX_FILES})
        if args.opencode_v1 is not None or args.serena or args.helper_model or args.reset_integrations:
            raise ValueError("OpenCode options require --host opencode")
        PATHS.update(hooks=HOME / "hooks.json", rtk=RTK)
    print("Host:", host, HOME)
    for folder in {BASE, HOME / "skills", *(HOME / "skills" / n for n in SKILLS), *(p.parent for p in PATHS.values())}:
        if folder.is_symlink() or folder.is_junction():
            raise ValueError(f"Directory link refused: {folder}")
    state = read(STATE)
    history = json.loads(state) if state else []
    known = {}
    for record in history:
        known.update(record["after"])
    old = {key: read(path) for key, path in PATHS.items() if key in known}
    drift = [key for key, sha in known.items() if digest(old[key]) != sha]
    if args.action == "status":
        print("Installed:", history[-1]["version"] if history else "no", "Snapshots:", len(history))
        if history:
            print("Profiles:", history[-1]["profiles"], "RTK option:", history[-1]["rtk"])
            if oc:
                options = history[-1]["opencode"]
                print("MCP requested:", list(options["mcp"]), "Helper:", options.get("model", "default"))
        for tool in ("git", "rg", "rtk", "ast-grep", "serena", host, "node" if oc else "ccusage"):
            print(tool, executable(tool) or "missing")
        if not drift:
            return
    if drift:
        raise ValueError("Local modifications, reconcile before changing: " + ", ".join(drift))
    if not history and args.action != "install":
        raise ValueError("No installation to change")
    targets = {}
    if args.action in ("install", "update"):
        if not oc and (HOME / "AGENTS.override.md").exists():
            raise ValueError("AGENTS.override.md found. Resolve instruction priority before installing.")
        previous = history[-1] if history else {}
        profiles = " ".join(sorted(set(args.profiles or previous.get("profiles", "general").split()) | {"general"}))
        rtk = args.rtk or (not args.reset_integrations and previous.get("rtk", False))
        if rtk and not shutil.which("rtk"):
            raise ValueError("Install RTK first or omit --rtk")
        source = SRC / "opencode" if oc else SRC
        options = opencode_options(args, previous, rtk) if oc else {}
        files = FILES + SHARED + (("plugin", "helper") if oc else CODEX_FILES)
        for key in files:
            if key.startswith("skills/unity-") and "unity" not in profiles.split():
                if key in known:
                    targets[key] = None
                continue
            old.setdefault(key, read(PATHS[key]))
            if key not in known and old[key] is not None:
                raise ValueError(f"Unmanaged file: {PATHS[key]}")
            if key.startswith("profiles/") and Path(key).stem.removesuffix("-live") not in profiles.split():
                targets[key] = None
                continue
            if key == "plugin":
                js = (source / ("plugin-v1.js" if options["legacy"] else "plugin.js")).read_text("utf8")
                value = js.replace("/* ECONOMY_OPTIONS */ {}", json.dumps(options)).encode()
            elif key == "helper":
                agent = (source / "agent.md").read_text("utf8")
                if options.get("model"):
                    agent = agent.replace("mode: subagent", "mode: subagent\nmodel: " + options["model"])
                value = agent.encode()
            elif key in ("usage.md", "economy-check.md", "INSTALL.md"):
                value = (source / key).read_bytes()
            else:
                value = (SRC / key).read_bytes()
            if key == "INSTALL.md":
                value = value.replace(b"@CHECKOUT@", str(SRC).encode())
            if key in ("economy-check.md", "profiles/unity.md"):
                value = value.replace(b"~/.codex/", (BASE.as_posix()+"/").encode())
            targets[key] = value
        old.setdefault("agents", read(PATHS["agents"]))
        targets["agents"] = make_rules(old["agents"], profiles, "agents" in known, BASE, source)
        if rtk and not oc:
            for key in ("rtk", "hooks"):
                old.setdefault(key, read(PATHS[key]))
            targets.update(plan_rtk(old))
        if not oc and args.context_mode:
            old.setdefault("hooks", read(PATHS["hooks"]))
            targets["hooks"] = context_hooks(targets.get("hooks", old["hooks"]), args.context_mode)
        changes = {k: v for k, v in targets.items() if old[k] != v}
        if not changes and previous.get("rtk") == rtk:
            print("Already up to date")
            return
        history.append(dict(version=targets["VERSION"].decode().strip(), profiles=profiles, rtk=rtk, opencode=options,
                            before={k: base64.b64encode(old[k]).decode() if old[k] is not None else None
                                    for k in changes},
                            after={k: digest(v) for k, v in changes.items()}))
    else:
        while history:
            record = history.pop()
            for key, data in record["before"].items():
                targets[key] = base64.b64decode(data, validate=True) if data is not None else None
            if args.action == "restore":
                break
        changes = {k: v for k, v in targets.items() if old[k] != v}
    print("Applying" if args.apply else "Preview", args.action)
    for key, value in changes.items():
        print("Remove" if value is None else "Write", PATHS[key])
    if not args.apply:
        return
    BASE.mkdir(parents=True, exist_ok=True)
    # Save original bytes on disk before touching shared files.
    backup = BASE / ("backup-" + uuid.uuid4().hex + ".json")
    write(backup, json.dumps({k: base64.b64encode(v).decode() if v is not None else None
                              for k, v in {**old, "history": state}.items() if k in changes or k == "history"}).encode())
    print("Local backup:", backup)
    done = []
    try:
        for key, value in changes.items():
            if read(PATHS[key]) != old[key]:
                raise ValueError(f"Concurrent change: {key}")
            write(PATHS[key], value)
            done.append(key)
        if read(STATE) != state:
            raise ValueError("Concurrent history change")
        write(STATE, json.dumps(history, indent=2).encode() if history else None)
    except BaseException:
        for key in reversed(done):
            write(PATHS[key], old[key])
        raise
    print("Done. Restart OpenCode." if oc else "Done. Open a new Codex chat. Review hook trust separately if enabled.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        sys.exit(f"Stopped: {error}")
