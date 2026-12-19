"""Extract one approved local document into a new private JSON file."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys


APP = Path(__file__).parent
MAX_INPUT = 16 * 1024**2


def run(data):
    # The parser gets bytes, not a document path, caller environment or working directory.
    try:
        job = subprocess.run([sys.executable, "-I", "-S", "-B", str(APP / "engine")],
                             input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             cwd="/", env={}, timeout=90, check=True)
        result = json.loads(job.stdout)
    except subprocess.TimeoutExpired:
        result = {"status": "unsupported", "reason": "timeout"}
    except (subprocess.CalledProcessError, ValueError):
        result = {"status": "unsupported", "reason": "parser-failed"}
    return {"version": 1, "sourceSha256": hashlib.sha256(data).hexdigest(),
            "sourceBytes": len(data), **result}


def check():
    mixed = run((APP / "probe.pdf").read_bytes())
    doc = run((APP / "probe.docx").read_bytes())
    pages = mixed.get("pages", [])
    if (len(pages) != 2 or pages[0] != {"page": 1, "ocr": False, "text": "First page"}
            or pages[1]["page"] != 2 or not pages[1]["ocr"]
            or not all(word in pages[1]["text"] for word in ("język", "polski", "English"))
            or doc.get("paragraphs") != [{"paragraph": 1, "text": "Próba"}]):
        print("document-text: check failed", file=sys.stderr)
        return 1
    print("ok: PDF text, scanned PDF (pol+eng OCR), DOCX paragraphs")
    return 0


def private(info, mode):
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != mode:
        raise ValueError


@contextmanager
def parent(path):
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts or not path.name:
        raise ValueError
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW_ANY)
    try:
        private(os.fstat(folder), 0o700)
        yield folder
    finally:
        os.close(folder)


def process(source):
    with parent(source) as folder:
        if not stat.S_ISREG(os.stat(source.name, dir_fd=folder, follow_symlinks=False).st_mode):
            raise ValueError
        fd = os.open(source.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            private(info, 0o600)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError
            if info.st_size > MAX_INPUT:
                return {"version": 1, "status": "unsupported", "reason": "input-limit"}
            data = stream.read(info.st_size + 1)
            if len(data) != info.st_size:
                raise ValueError
    return run(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exercise all three paths offline")
    parser.add_argument("--out", type=Path, help="new absolute path in a private folder")
    parser.add_argument("source", nargs="?", type=Path, help="absolute path to a private PDF or DOCX")
    args = parser.parse_args()
    if args.check and not (args.out or args.source):
        return check()
    if args.check or not (args.out and args.source):
        parser.error("use --check or --out RESULT SOURCE")
    result = process(args.source)
    payload = (json.dumps(result, ensure_ascii=False) + "\n").encode()
    with parent(args.out) as folder:
        fd = os.open(args.out.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
    if result["status"] != "ok":
        print("unsupported:", result["reason"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except (OSError, ValueError):
        sys.exit("document-text: check private paths, permissions and destination")
