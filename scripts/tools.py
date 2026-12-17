"""Optional per-tool installs. Never remove or upgrade an existing CLI."""
import argparse
import shutil
import subprocess
import sys

PACKAGES = {
    "rtk": ("winget", "install", "--exact", "--id", "rtk-ai.rtk", "--source", "winget"),
    "rg": ("winget", "install", "--exact", "--id", "BurntSushi.ripgrep.MSVC", "--source", "winget"),
    "ast-grep": ("npm", "install", "--global", "@ast-grep/cli@0.51.4"),
    "ccusage": ("npm", "install", "--global", "ccusage@20.1.3"),
    "serena": ("uv", "tool", "install", "-p", "3.13", "serena-agent"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="+", choices=PACKAGES)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    failed = []
    for name in dict.fromkeys(args.names):
        if shutil.which(name):
            print("Already available:", name)
            continue
        manager, *options = PACKAGES[name]
        exe = shutil.which(manager + ".cmd" if manager == "npm" and sys.platform == "win32" else manager)
        print("Plan:", manager, *options, flush=True)
        if not exe:
            print("Unavailable:", manager)
            failed.append(name)
        elif args.apply:
            code = subprocess.run([exe, *options]).returncode
            print(name, "exit:", code)
            if code:
                failed.append(name)
    if failed:
        sys.exit("Incomplete: " + ", ".join(failed))


if __name__ == "__main__":
    main()
