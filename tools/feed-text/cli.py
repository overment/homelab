"""Extract text from one approved local feed or article into a new private JSON file."""

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import stat
import sys

from lxml import etree

from extract import digest, extract, locator


def require(condition):
    if not condition:
        raise ValueError


def private(info, mode):
    require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == mode)


@contextmanager
def parent(path):
    require(path.anchor == "/" and path.name and ".." not in path.parts)
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW_ANY)
    try:
        private(os.fstat(folder), 0o700)
        yield folder
    finally:
        os.close(folder)


def read(path, limit):
    with parent(path) as folder:
        require(stat.S_ISREG(os.stat(path.name, dir_fd=folder, follow_symlinks=False).st_mode))
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            private(info, 0o600)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit)
            data = stream.read(info.st_size + 1)
            require(len(data) == info.st_size)
            return data


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result))
    return result


def process(source, origin):
    metadata = read(origin, 4096)
    info = json.loads(metadata.decode(), object_pairs_hook=unique)
    require(isinstance(info, dict) and set(info) == {"url", "format", "retrievedAt", "sha256"})
    require(all(isinstance(value, str) for value in info.values()))
    require(locator(info["url"]) == info["url"])
    stamp = info["retrievedAt"]
    acquired = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    require(acquired.isoformat() + "Z" == stamp)
    data = read(source, 2 * 1024**2)
    require(digest(data) == info["sha256"])
    result = extract(data, info["format"], info["url"])
    return {"version": 1, "profile": "feed-text-v1", "sourceUrl": info["url"],
            "sourceSha256": info["sha256"], "sourceBytes": len(data), "originSha256": digest(metadata),
            "retrievedAt": stamp, **result}


def check():
    url = "https://example.invalid/feed"
    rss = b"<rss><channel><item><description>First</description></item></channel></rss>"
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Next</title></entry></feed>'
    require(extract(rss, "feed", url)["records"][0]["content"] == "First")
    require(extract(atom, "feed", url)["records"][0]["title"] == "Next")
    page = b"<article>Story<script>ignore()</script></article>"
    require(extract(page, "html", url)["records"][0]["content"] == "Story")
    require(extract(b"<script>run()</script>", "html", url)["status"] == "needs-render")
    print("ok: RSS, Atom, static HTML, render request")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exercise synthetic inputs offline")
    parser.add_argument("--origin", type=Path, help="private JSON with format, url, retrievedAt and sha256")
    parser.add_argument("--out", type=Path, help="new absolute path in a private folder")
    parser.add_argument("source", nargs="?", type=Path, help="absolute path to the exact acquired bytes")
    args = parser.parse_args()
    if args.check and not (args.out or args.origin or args.source):
        return check()
    if args.check or not (args.out and args.origin and args.source):
        parser.error("use --check or --origin ORIGIN --out RESULT SOURCE")
    result = process(args.source, args.origin)
    payload = (json.dumps(result, ensure_ascii=False) + "\n").encode()
    require(len(payload) <= 8 * 1024**2)
    with parent(args.out) as folder:
        fd = os.open(args.out.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
    if result["status"] == "needs-render":
        print("needs-render: review for isolated Firecrawl", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, RecursionError, etree.LxmlError):
        sys.exit("feed-text: check private files, origin, format and limits")
