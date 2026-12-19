#!/bin/bash
# Inspect a built closure without passing values to commands or reporting paths.
set -eu
exec python3 -IBS - "$@" <<'PY'
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

parser = argparse.ArgumentParser(prog='secrets-absent-from-store.sh')
parser.add_argument('--system', type=Path, required=True, help='built system output')
parser.add_argument('files', type=Path, nargs='+', help='explicit env files or PEM files')
args = parser.parse_args()
markers = re.compile(rb'sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----')


def values(path):
    data = path.read_bytes()
    if b'-----BEGIN' in data:
        return {line for line in data.splitlines() if len(line) >= 40 and not line.startswith(b'-----')}
    entries = re.findall(rb'^(?:export\s+)?[A-Za-z_][A-Za-z0-9_]*=([^\r\n]*)', data, re.M)
    return {entry.strip(b'\'"') for entry in entries if len(entry.strip(b'\'"')) >= 12}


def fail(error):
    raise error


def regular(path):
    if path.is_symlink():
        return  # referenced outputs are enumerated by Nix, not by following links
    if path.is_dir():
        for root, _, files in os.walk(path, onerror=fail):
            for name in files:
                file = Path(root) / name
                if not file.is_symlink():
                    yield file
    else:
        yield path


try:
    needles = set()
    for path in args.files:
        found = values(path)
        if not found:
            sys.exit('No supported values in an input file. Check the format and minimum length.')
        needles.update(found)
    system = args.system.resolve(strict=True)
    paths = subprocess.check_output(['nix-store', '--query', '--requisites', system],
                                    stderr=subprocess.DEVNULL, text=True).splitlines()
    if str(system) not in paths:
        raise ValueError
    overlap = max(128, max(map(len, needles)))
    checked = 0
    for root in paths:
        for file in regular(Path(root)):
            checked += 1
            with file.open('rb') as stream:
                tail = b''
                while chunk := stream.read(1024 * 1024):
                    data = tail + chunk
                    if any(value in data for value in needles) or (Path(root) == system and markers.search(data)):
                        sys.exit('Possible secret in the closure. Stop and investigate privately.')
                    tail = data[-overlap:]
    if not checked:
        raise ValueError
except (OSError, ValueError, subprocess.SubprocessError):
    sys.exit('Incomplete check. Verify the inputs, closure and read access.')
print(f'No match in {checked} regular files.')
PY
