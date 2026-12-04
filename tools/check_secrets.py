"""Refuse to commit keys, passwords or personal details.

    python3 tools/check_secrets.py            # scan every file git would publish
    python3 tools/check_secrets.py --staged   # scan what's staged (the pre-commit hook)
    python3 tools/check_secrets.py --install  # install it as this repo's pre-commit hook

Catches: ESPHome API keys (32-byte base64), Thread datasets and other long hex
keys, literal values for key/password/ssid/tlv/token fields (anything that isn't
`!secret ...` or a PASTE_ placeholder), Thread/IPv6 home addresses, emails, and
files that should never be in git (secrets.yaml, firmware builds).

Add your own words (your name, street, a fan code) one per line to
`.secrets-check-words`. That file is git-ignored, so the list stays private.
Exit code 1 = something found; the commit is blocked.
"""
import os
import re
import stat
import subprocess
import sys

ROOT = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or "."

PATTERNS = [
    ("ESPHome API key (32-byte base64)", re.compile(r"[A-Za-z0-9+/]{43}=")),
    ("long hex string (Thread dataset / network key)", re.compile(r"\b[0-9a-fA-F]{40,}\b")),
    ("literal secret value", re.compile(
        r"\b(api_key|key|password|wifi_password|ssid|wifi_ssid|psk|thread_tlv|tlv|token|ota_password)\s*:\s*"
        r"[\"']?(?!!secret)(?!PASTE_)(?!<)[^\s\"'#]{6,}", re.I)),
    ("home IPv6 address", re.compile(r"\bf[cd][0-9a-f]{2}:[0-9a-f]{1,4}:[0-9a-f]{1,4}:", re.I)),
    ("email address", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
]
BAD_FILES = re.compile(r"(^|/)(secrets\.yaml|\.esphome/|.*\.bin$|.*\.elf$)")
SELF = "tools/check_secrets.py"


def private_words():
    path = os.path.join(ROOT, ".secrets-check-words")
    if not os.path.exists(path):
        return []
    return [w.strip() for w in open(path) if w.strip() and not w.startswith("#")]


def files_to_scan(staged):
    if staged:
        names = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                               capture_output=True, text=True, cwd=ROOT).stdout.split()
        read = lambda n: subprocess.run(["git", "show", f":{n}"], capture_output=True, cwd=ROOT).stdout
    else:
        names = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                               capture_output=True, text=True, cwd=ROOT).stdout.split()
        read = lambda n: open(os.path.join(ROOT, n), "rb").read()
    return [(n, read(n)) for n in names]


def scan(staged=False):
    words = private_words()
    problems = []
    for name, data in files_to_scan(staged):
        if BAD_FILES.search(name):
            problems.append((name, 0, "file must not be committed"))
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for ln, line in enumerate(text.splitlines(), 1):
            if name == SELF and ("re.compile" in line or line.lstrip().startswith(("r\"", "(\""))):
                continue  # this file's own patterns
            for label, pat in PATTERNS:
                if pat.search(line):
                    problems.append((name, ln, label))
            for w in words:
                if w.lower() in line.lower():
                    problems.append((name, ln, "a word from .secrets-check-words"))
    return problems


def install():
    hook = os.path.join(ROOT, ".git", "hooks", "pre-commit")
    with open(hook, "w") as f:
        f.write("#!/bin/sh\nexec python3 tools/check_secrets.py --staged\n")
    os.chmod(hook, os.stat(hook).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    print("Installed: every commit is checked first.")


if __name__ == "__main__":
    if "--install" in sys.argv:
        install()
        sys.exit()
    found = scan(staged="--staged" in sys.argv)
    for name, ln, label in found:
        print(f"  {name}:{ln}  {label}" if ln else f"  {name}  {label}")
    if found:
        print(f"\nBlocked: {len(found)} possible secret(s) or personal detail(s). Fix them, then commit again.")
        sys.exit(1)
    print("Clean: no keys or personal details found.")
