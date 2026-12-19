"""Validate one private research snapshot, preview expiry or check a replay key. Read only."""

import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone


MANIFEST_LIMIT = 1024 ** 2
FILE_LIMIT = 1024 ** 3
TOTAL_LIMIT = 4 * FILE_LIMIT
COUNT_LIMIT = 1024
FOLDERS = {"source": "raw", "text": "derived", "frame": "derived",
           "inference": "derived", "evaluation": "evaluations"}
ID = re.compile(r"[a-z][a-z0-9-]{0,47}")
HASH = re.compile(r"[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


class Refusal(Exception):
    """Only fixed diagnostics, never paths, request values or parser errors."""


def require(condition, reason="invalid manifest"):
    if not condition:
        raise Refusal(reason)


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def source_ref(request):
    """Project a request onto its public locator only. Never copy headers."""
    url = request["url"]
    require(isinstance(url, str) and url.isascii() and url.isprintable())
    ref = url.split("?", 1)[0].split("#", 1)[0]
    require(len(ref) <= 512 and re.fullmatch(
        r"local:[a-z][a-z0-9-]{0,47}|https://[a-z0-9.-]+(?:/[A-Za-z0-9._~-]+)*/?", ref))
    require(not any(part in (".", "..") for part in ref.split("/")))
    return ref


def replay_key(scope, item, previous):
    """Compute from the requested recipe and pinned inputs, not the new output."""
    recipe = {"version": 1, "scope": scope, "kind": item["kind"], "producer": item["producer"],
              "parents": [[p, previous[p]["key"], previous[p]["sha256"]] for p in item["parents"]]}
    if item["kind"] == "source":
        recipe["input"] = [item["source"], item["sha256"]]
    data = json.dumps(recipe, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def check_producer(producer, kind):
    require(isinstance(producer, dict) and set(producer) == {"tool", "revision", "model", "settings"})
    require(matches(ID, producer["tool"]))
    require(matches(REVISION, producer["revision"]))
    model = producer["model"]
    if model is not None:
        require(kind in ("inference", "evaluation") and matches(ID, model))
    else:
        require(kind != "inference")
    settings = producer["settings"]
    require(isinstance(settings, dict) and matches(ID, settings.get("profile")))
    require(set(settings) <= {"profile", "frameMs", "seed", "temperatureMilli", "promptSha256"})
    for key in ("frameMs", "seed", "temperatureMilli"):
        if key in settings:
            require(type(settings[key]) is int and 0 <= settings[key] < 2 ** 53)
    if "promptSha256" in settings:
        require(matches(HASH, settings["promptSha256"]))


def timestamp(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def records(manifest, scope):
    require(isinstance(manifest, dict) and set(manifest) == {"version", "scope", "artifacts"})
    require(type(manifest["version"]) is int and manifest["version"] == 1)
    require(manifest["scope"] == scope, "scope mismatch")
    items = manifest["artifacts"]
    require(isinstance(items, list) and 0 < len(items) <= COUNT_LIMIT)
    previous, created, expiry, inferred = {}, {}, {}, {}
    fields = {"id", "kind", "createdAt", "expiresAt", "bytes", "sha256", "producer", "parents", "key"}
    now = datetime.now(timezone.utc)
    for item in items:
        require(isinstance(item, dict) and item.get("kind") in FOLDERS)
        kind = item["kind"]
        source = kind == "source"
        require(set(item) == (fields | {"source"} if source else fields))
        name, parents = item["id"], item["parents"]
        require(matches(ID, name) and name not in previous)
        require(isinstance(parents, list) and all(p in previous for p in parents))
        require(len(set(parents)) == len(parents) and (not parents) == source)
        if source:
            require(source_ref({"url": item["source"]}) == item["source"])
        check_producer(item["producer"], kind)
        require(type(item["bytes"]) is int and 0 < item["bytes"] <= FILE_LIMIT)
        require(matches(HASH, item["sha256"]))
        require(item["key"] == replay_key(scope, item, previous), "recipe mismatch")
        start, end = timestamp(item["createdAt"]), timestamp(item["expiresAt"])
        require(start <= now and start < end)
        require(all(created[p] <= start < expiry[p] for p in parents))
        created[name] = start
        expiry[name] = min([end] + [expiry[p] for p in parents])
        inferred[name] = item["producer"]["model"] is not None or any(inferred[p] for p in parents)
        previous[name] = item
    return previous, expiry, inferred


def unique_object(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def private(info, mode):
    require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == mode, "not owner-only")


@contextmanager
def directory(parent, name, trusted=False):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if not trusted:
            private(os.fstat(fd), 0o700)
        yield fd
    finally:
        os.close(fd)


@contextmanager
def snapshot(base, project, purpose):
    require(matches(ID, project) and matches(ID, purpose), "invalid scope")
    parts = base.split("/")
    require(parts[0] == "" and all(p not in ("", ".", "..") for p in parts[1:]), "invalid base")
    # Walk from / without following even an intermediate symbolic link.
    with ExitStack() as stack:
        fd = stack.enter_context(directory(None, "/", trusted=True))
        for part in parts[1:-1]:
            fd = stack.enter_context(directory(fd, part, trusted=True))
        for part in (parts[-1], project, purpose):
            fd = stack.enter_context(directory(fd, part))
        yield fd


def names(fd):
    with os.scandir(fd) as entries:
        result = set()
        for entry in entries:
            require(len(result) < COUNT_LIMIT, "too many files")
            result.add(entry.name)
        return result


@contextmanager
def regular(parent, name, limit):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode), "not a regular file")
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        private(info, 0o600)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe file")
        require(info.st_size <= limit, "byte limit exceeded")
        yield stream, info.st_size


def verify(stream, size, item):
    require(size == item["bytes"], "size mismatch")
    digest = hashlib.sha256()
    while size:
        chunk = stream.read(min(size, 1024 ** 2))
        require(chunk, "short read")
        digest.update(chunk)
        size -= len(chunk)
    require(not stream.read(1) and digest.hexdigest() == item["sha256"], "hash mismatch")


def validate(base, project, purpose):
    with snapshot(base, project, purpose) as root:
        folders = set(FOLDERS.values()) | {"cache"}
        require(names(root) == folders | {"manifest.json"}, "incomplete snapshot")
        with regular(root, "manifest.json", MANIFEST_LIMIT) as (stream, size):
            data = stream.read(size + 1)
            require(len(data) == size)
            manifest = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
        items, expiry, inferred = records(manifest, {"project": project, "purpose": purpose})
        total = sum(item["bytes"] for item in items.values())
        require(total <= TOTAL_LIMIT, "byte limit exceeded")
        cache_bytes = 0
        for folder in sorted(folders):
            with directory(root, folder) as fd:
                files = names(fd)
                if folder == "cache":
                    for name in files:
                        require(matches(ID, name), "invalid cache name")
                        with regular(fd, name, FILE_LIMIT) as (_, size):
                            cache_bytes += size
                            require(total + cache_bytes <= TOTAL_LIMIT, "byte limit exceeded")
                    continue
                expected = {name for name, item in items.items() if FOLDERS[item["kind"]] == folder}
                require(files == expected, "inventory mismatch")
                for name in files:
                    with regular(fd, name, FILE_LIMIT) as (stream, size):
                        verify(stream, size, items[name])
    return items, expiry, inferred, cache_bytes


def main(args):
    if not ((len(args) == 4 and args[0] in ("check", "preview")) or
            (len(args) == 6 and args[0] == "reuse")):
        print("usage: media_artifacts.py check|preview|reuse BASE PROJECT PURPOSE [ID KEY]", file=sys.stderr)
        return 2
    action, base, project, purpose, *target = args
    try:
        items, expiry, inferred, cache_bytes = validate(base, project, purpose)
        now = datetime.now(timezone.utc)
        expired = {name for name in items if now >= expiry[name]}
        if action == "preview":
            print(f"disposable cache: {cache_bytes} bytes")
            for name in reversed(items):
                if name in expired:
                    item = items[name]
                    print(f"expired {FOLDERS[item['kind']]}/{name}: {item['bytes']} bytes")
        elif action == "reuse":
            name, key = target
            require(name in items and name not in expired and items[name]["key"] == key, "miss")
            print(f"hit {items[name]['kind']} model-derived={str(inferred[name]).lower()}")
        else:
            require(not expired, "expired artifacts")
            print(f"ok: {len(items)} artifacts")
    except Refusal as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        print("refused: invalid snapshot", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
