"""Offline Unity log summaries. Cursors authenticate the complete preceding byte prefix."""
import argparse
import hashlib
import re
from collections import Counter
from pathlib import Path


def register(commands):
    sub = commands.add_parser("log", help="Summarize a Unity text log")
    sub.add_argument("path", type=Path)
    mode = sub.add_mutually_exclusive_group()
    mode.add_argument("--mark", action="store_true")
    mode.add_argument("--since")
    sub.add_argument("--limit", type=int, default=12)
    sub.set_defaults(run=run)


def cursor(data):
    return f"v1:{len(data)}:{hashlib.sha256(data).hexdigest()}"


def clean(s):
    # Avoid terminal control sequences and bound individual output lines.
    s = re.sub(r"(?i)(\b(?:authorization|password|api[_-]?key|token)\s*[:=]\s*)(?:Bearer\s+)?[^,\s]+",r"\1[redacted]",s)
    s = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", s)
    return "".join(c for c in s if c.isprintable() or c == "\t")[:400]


COMPILER = re.compile(r"^(.+?\(\d+(?:,\d+)?\))\s*:\s*(error|warning)\s+([A-Z]+\d+)\s*:", re.I)
EXCEPTION = re.compile(r"\b[\w.]+(?:Exception|Error):")
BUILD = re.compile(r"(?:Build completed with a result of\s+['\"]?|^DisplayProgressNotification:\s*Build\s+|^Build\s+)(Failed|Succeeded|Successful|Cancelled|Canceled)\b", re.I)
STACK = re.compile(r"^\s*(?:at\s+\S|[\w.]+:.*\(|\(at .+\)|UnityEngine\.|UnityEditor\.)")


def summarize(lines, limit):
    errors, warnings = Counter(), Counter()
    stacks = {}
    outcome = None
    pending = None
    for raw in lines:
        line = clean(raw.strip())
        build = BUILD.search(line)
        if build:
            outcome = "Succeeded" if build[1].lower()=="successful" else build[1]
            if outcome.lower() != "succeeded":
                errors[line] += 1
            pending = None
            continue
        if re.search(r"\b(?:BuildFailedException|Error building Player|Aborting batchmode due to failure)|^Scripts have compiler errors|(?:^|: )error (?:CS|BC|IL)\d+|will exit with return code [1-9]",line,re.I):
            errors[line] += 1
            pending = line
            continue
        compiler = COMPILER.match(line)
        if compiler:
            (errors if compiler.group(2).lower() == "error" else warnings)[line] += 1
            pending = None
        elif EXCEPTION.search(line) or line.startswith(("Exception:", "Assertion failed", "AssertionException:")):
            errors[line] += 1
            pending = line
        elif re.search(r"\b(?:error|fatal)\s*:", line, re.I) or "Error building Player" in line:
            errors[line] += 1
            pending = line
        elif re.search(r"\bwarning\s*:", line, re.I):
            warnings[line] += 1
            pending = None
        elif pending and STACK.search(raw):
            if pending not in stacks:
                stacks[pending] = clean(raw.strip())
            pending = None
        elif line:
            pending = None
    print("Build:", outcome or "unknown")
    for title, counts in (("Errors", errors), ("Warnings", warnings)):
        print(f"{title}: {sum(counts.values())} ({len(counts)} unique)")
        for message, count in list(counts.items())[:limit]:
            print(f"  [{count}] {message}")
            if message in stacks:
                print("    " + stacks[message])
        if len(counts) > limit:
            print(f"  ... {len(counts) - limit} more")
    return int(bool(errors))


def run(args):
    try:
        if not 1 <= args.limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        data = args.path.read_bytes()
        if args.mark:
            print(cursor(data))
            return 0
        if args.since is not None:
            match = re.fullmatch(r"v1:(\d{1,20}):([0-9a-f]{64})", args.since)
            if not match:
                raise ValueError("invalid cursor")
            offset = int(match.group(1))
            if offset > len(data) or cursor(data[:offset]) != args.since:
                raise ValueError("stale cursor: file truncated or rotated")
            data = data[offset:]
        text = data.decode("utf-8-sig", errors="strict")
        return summarize(text.splitlines(), args.limit)
    except (OSError, ValueError, UnicodeError) as exc:
        import sys
        print("log:", clean(str(exc)), file=sys.stderr)
        return 2
