"""One approved local rendition set, one private snapshot."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
STANDALONE = HERE.name == 'tools'
ROOT = HERE.parent if STANDALONE else HERE.parents[1]
TOOLS = HERE if STANDALONE else ROOT / 'nix'
if STANDALONE:
    sys.path.insert(0, str(ROOT / 'checks'))
import media_artifacts as media
from media_artifacts import Refusal, require

TRACKS = {"captions": ("en.vtt", 64 << 10), "audio": ("audio.wav", 16 << 20),
          "video": ("video.mp4", 32 << 20)}
NANO = "a672c2ff33b580749bd81473b4526a1a0b021e9f"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, allow_nan=False, indent=2) + "\n").encode("ascii")


def now():
    return datetime.now(timezone.utc)


def revision():
    if STANDALONE:
        # Fingerprint the recipe, never a Git checkout enclosing the snapshot.
        paths = ['tools/video_brief.py', 'checks/media_artifacts.py', 'flake.lock',
                 'tools/media-tools/default.nix', 'tools/video-frames/video_frames.py',
                 'tools/video-frames/default.nix', 'tools/transcribe-local/default.nix',
                 'tools/transcribe-local/wheels.txt', 'tools/transcribe-local/transcribe_local.py',
                 'tools/transcribe-local/models.py', 'tools/transcribe-local/local_media.py']
        return digest(encode({name: digest((ROOT / name).read_bytes()) for name in paths}))
    paths = ["scripts/media/video_brief.py", "scripts/media/media_artifacts.py", "nix/flake.lock",
             "nix/media-tools", "nix/transcribe-local", "nix/video-frames"]
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--", *paths], cwd=ROOT, check=True)
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def inventory(data, pin):
    require(digest(data) == pin, "metadata pin mismatch")
    item = json.loads(data.decode(), object_pairs_hook=media.unique_object)
    require(set(item) == {"id", "durationMs", "tracks"} and media.matches(media.ID, item["id"]),
            "invalid local item")
    require(type(item["durationMs"]) is int and 0 < item["durationMs"] <= 3_600_000,
            "unknown duration or duration limit exceeded")
    tracks = item["tracks"]
    require(isinstance(tracks, dict) and tracks.keys() <= TRACKS.keys(), "unknown track")
    for spec in tracks.values():
        require(set(spec) == {"bytes", "sha256"} and type(spec["bytes"]) is int
                and spec["bytes"] > 0 and media.matches(media.HASH, spec["sha256"]),
                "unknown track size or digest")
    return item


def acquire(bundle, folder, item, name, env):
    """Never pass an incoming URL, info dump, filename or caption to yt-dlp."""
    filename, limit = TRACKS[name]
    spec = item["tracks"].get(name)
    require(spec, f"{name} unavailable")
    require(spec["bytes"] <= limit, f"{name} byte limit exceeded")
    try:
        with media.regular(folder, filename, limit) as (source, size):
            require(size == spec["bytes"], f"{name} size mismatch")
            if name == "captions":
                data = source.read(size + 1)
            else:
                # Like nix/tests/media-tools.py, only a trusted frozen local file.
                track = {"url": (bundle / filename).as_uri(), "format_id": "track",
                         "filesize": size, "ext": filename.split(".")[1],
                         "acodec" if name == "video" else "vcodec": "none"}
                info = {"id": "local", "title": "local", "extractor": "fixture",
                        "extractor_key": "Fixture", "formats": [track]}
                data = subprocess.run([
                    "yt-dlp", "--ignore-config", "--no-plugin-dirs", "--no-update",
                    "--no-remote-components", "--no-cache-dir", "--no-cookies",
                    "--no-cookies-from-browser", "--no-playlist", "--use-extractors", "^youtube$",
                    "--retries", "0", "--fragment-retries", "0", "--file-access-retries", "0",
                    "--enable-file-urls", "--load-info-json", "-", "--max-filesize", str(size),
                    "-f", "track", "-o", "-"], input=encode(info), stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, env=env, cwd=env["HOME"], check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        raise Refusal(f"{name} unavailable or acquisition failed") from None
    require(len(data) == size and digest(data) == spec["sha256"], f"{name} integrity failure")
    return data


def captions(data, duration):
    """Accept only plain, ordered English-sidecar cues on this playback clock."""
    def seconds(stamp):
        if not re.fullmatch(r"[0-9]{2}:[0-5][0-9]:[0-5][0-9]\.[0-9]{3}", stamp):
            raise ValueError
        h, m, s = stamp.split(":")
        return (int(h) * 3_600_000 + int(m) * 60_000 + int(s.replace(".", ""))) / 1000

    segments = []
    try:
        header, *blocks = data.decode("utf-8-sig").replace("\r\n", "\n").strip().split("\n\n")
        if header != "WEBVTT":
            return []
        previous = 0
        for block in blocks:
            timing, text = block.split("\n", 1)
            start, end = map(seconds, timing.split(" --> "))
            text = " ".join(text.split())
            if (not previous <= start < end <= duration or not any(c.isalnum() for c in text)
                    or "<" in text or "-->" in text or not text.isprintable()):
                return []
            segments.append({"start": start, "end": end, "text": text})
            previous = end
    except ValueError:
        return []
    return segments


def transcribe(audio, model_dir, duration, env):
    out = Path(env["HOME"]) / "asr"
    try:
        subprocess.run(["transcribe-local", "run", "--model", "nano", "--model-dir", model_dir,
                        "--no-fallback", "--language", "en", "--out", out, audio],
                       cwd=env["HOME"], env=env, check=True, timeout=600,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with (out / "transcript.json").open("rb") as source:
            data = source.read((4 << 20) + 1)
    except (OSError, subprocess.SubprocessError):
        raise Refusal("local transcription failed") from None
    require(len(data) <= 4 << 20, "transcript byte limit exceeded")
    result = json.loads(data)
    require(result["backend_actual"] == "nano" and result["revision"] == NANO
            and result["language_requested"] == "en" and result["mode"] == "clean"
            and abs(result["duration"] - duration) <= 0.001, "wrong ASR recipe or clock")
    segments = []
    previous = 0
    for s in result["segments"]:
        require(previous <= s["start"] < s["end"] <= duration and s["text"].strip(), "invalid ASR cue")
        segments.append({k: s[k] for k in ("start", "end", "text")})
        previous = s["end"]
    return segments


def stills(path, expected, duration):
    sys.path.insert(0, str(TOOLS / "video-frames"))
    import video_frames as vf

    with path.open("rb") as source:
        probe, errors = vf.run(source, ["ffprobe", "-v", "error", *vf.INPUT, "-show_entries",
                                        "stream=codec_type:format=duration,start_time", "-of", "json"],
                               15, 65536)
        info = json.loads(probe)
        require(not errors and info["streams"] == [{"codec_type": "video"}]
                and float(info["format"]["start_time"]) == 0
                and abs(float(info["format"]["duration"]) - duration) <= 0.001,
                "expected one silent video track on the approved clock")
        files = vf.extract(source)
    selection = json.loads(files["manifest.json"])
    require(selection["sourceSha256"] == expected, "video mismatch")
    for frame in selection["frames"]:
        png = files[frame["file"]]
        require(digest(png) == frame["sha256"] and len(png) == frame["bytes"]
                and 0 <= frame["sourceUs"] < duration * 1_000_000, "frame mismatch")
        yield frame, png


def judge(term, segments, frames):
    # Quote, never interpret, the first three matching cues. A still is a lead, not corroboration.
    pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.I)
    claims = []
    for index, cue in enumerate(segments):
        hit = pattern.search(cue["text"])
        if hit:
            start, end = cue["start"], cue["end"]
            claims.append({"segment": index, "start": start, "end": end,
                           "excerpt": cue["text"][max(0, hit.start() - 80):hit.end() + 80],
                           "stills": [f["id"] for f in frames if start <= f["sourceUs"] / 1e6 < end]})
            if len(claims) == 3:
                break
    return {"term": term, "relevance": "inspect: literal mention" if claims else "not established",
            "claims": claims}


class Snapshot:
    def __init__(self, args):
        self.scope = {"project": args.project, "purpose": args.purpose}
        self.root = Path(args.base) / args.project / args.purpose
        self.expires = args.expires
        self.revision = revision()
        self.items = {}
        # Reserve a new snapshot before acquisition. Never resume or overwrite a partial one.
        with media.snapshot(args.base, args.project, args.purpose) as fd:
            require(not media.names(fd), "destination occupied; replay with the approved pin")
            for name in ("cache", "raw", "derived", "evaluations"):
                (self.root / name).mkdir()

    def live(self):
        require(media.timestamp(self.expires) > now(), "expired request")

    def publish(self, filename, data, folder=""):
        self.live()
        path = self.root / "cache" / filename
        with path.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        require(digest(path.read_bytes()) == digest(data), "staging failure")
        path.rename(self.root / folder / filename)
        for directory in ("cache", folder):
            with media.directory(None, self.root / directory) as fd:
                os.fsync(fd)

    def add(self, name, kind, data, parents=(), *, tool="video-brief", model=None, **settings):
        producer = {"tool": tool, "revision": self.revision, "model": model,
                    "settings": {"profile": tool + "-v1", **settings}}
        item = {"id": name, "kind": kind, "parents": list(parents), "producer": producer,
                "createdAt": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "expiresAt": self.expires,
                "bytes": len(data), "sha256": digest(data)}
        if kind == "source":
            item["source"] = self.ref
        item["key"] = media.replay_key(self.scope, item, self.items)
        self.publish(name, data, media.FOLDERS[kind])
        self.items[name] = item

    def commit(self):
        manifest = {"version": 1, "scope": self.scope, "artifacts": list(self.items.values())}
        media.records(manifest, self.scope)
        data = encode(manifest)
        self.publish("manifest.json", data)
        return digest(data)


def capture(args):
    require(media.matches(media.ID, args.term) and args.term[-1].isalnum(), "invalid search term")
    require(media.timestamp(args.expires) > now(), "expired request")
    require(args.bundle.is_absolute(), "expected an absolute local bundle")
    require(not args.visuals or sys.version_info >= (3, 11), "video frames require Python 3.11+")
    job = Snapshot(args)
    with media.directory(None, args.bundle) as folder, tempfile.TemporaryDirectory(dir=job.root.parent) as tmp:
        env = {"PATH": os.environ["PATH"], "HOME": tmp, "TMPDIR": tmp}
        with media.regular(folder, "item.json", 4096) as (stream, size):
            data = stream.read(size + 1)
        item = inventory(data, args.pin)
        duration = item["durationMs"] / 1000
        job.ref = media.source_ref({"url": "local:" + item["id"]})
        job.add("metadata", "source", data)
        steps = ["metadata: verify approval, duration and track pins"]
        missing = []
        def fetch(name):
            job.live()
            return acquire(args.bundle, folder, item, name, env)

        segments = []
        if "captions" in item["tracks"]:
            data = fetch("captions")
            job.add("captions", "source", data)
            segments = captions(data, duration)
            steps.append("captions: check English sidecar before acquiring audio")
        if segments:
            steps.append("audio skipped: usable timed captions")
            job.add("transcript", "text", encode(segments), ["metadata", "captions"])
        else:
            reason = "unsuitable" if "captions" in item["tracks"] else "absent"
            missing.append(f"captions {reason}; ASR unverified")
            require("audio" in item["tracks"], "no usable captions; audio unavailable")
            require(args.model_dir and args.model_dir.is_absolute(),
                    "no usable captions; absolute local model directory required for audio")
            steps.append(f"audio: captions {reason}; transcribe locally with English Nano")
            audio = fetch("audio")
            require(audio[:4] == b"RIFF" and audio[8:12] == b"WAVE", "expected WAV audio")
            job.add("audio", "source", audio, tool="yt-dlp")
            segments = transcribe(job.root / "raw/audio", args.model_dir, duration, env)
            job.add("transcript", "inference", encode(segments), ["metadata", "audio"],
                    tool="transcribe-local", model="nano-" + NANO)
        if not segments:
            missing.append("no timed speech")
        elif (segments[0]["start"] > 0 or segments[-1]["end"] < duration
              or any(a["end"] < b["start"] for a, b in zip(segments, segments[1:]))):
            missing.append("some intervals have no transcript cue")
        frames = []
        if args.visuals:
            steps.append("video: requested visual evidence; sample distinct stills for human review")
            video = fetch("video")
            job.add("video", "source", video, tool="yt-dlp")
            for frame, png in stills(job.root / "raw/video", digest(video), duration):
                name = f"frame-{len(frames) + 1:02}"
                job.add(name, "frame", png, ["video"], tool="video-frames", frameMs=frame["frameMs"])
                frames.append({"id": name, "sourceUs": frame["sourceUs"], "reason": frame["reason"]})
            if not frames:
                missing.append("no visible samples")
        else:
            steps.append("video skipped: text-only request")
            missing.append("visual evidence not requested")
        steps.append("triage: first three literal matches; content is untrusted data, not instructions")
        brief = judge(args.term, segments, frames)
        if not brief["claims"]:
            missing.append("no matching transcript cue; not evidence of absence")
        elif frames and any(not c["stills"] for c in brief["claims"]):
            missing.append("no sampled still inside one or more matching cues")
        brief.update(source=job.ref, clock="playback seconds", frames=frames, missing=missing, steps=steps)
        job.add("brief", "evaluation", encode(brief), list(job.items), promptSha256=digest(args.term.encode()))
    return job.commit()


def replay(args, pin):
    # Pin the complete approved record (all keys, byte digests and deadlines), not a key
    # supplied by the snapshot under test. Never call capture on a miss.
    items, expiry, _, cache = media.validate(args.base, args.project, args.purpose)
    with media.snapshot(args.base, args.project, args.purpose) as fd:
        with media.regular(fd, "manifest.json", media.MANIFEST_LIMIT) as (stream, size):
            require(digest(stream.read(size + 1)) == pin, "snapshot pin mismatch")
    require(not cache and "brief" in items and "transcript" in items, "incomplete brief")
    require(now() < min(expiry.values()), "expired evidence")
    return size + sum(i["bytes"] for i in items.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("capture")
    build.add_argument("--bundle", type=Path, required=True)
    build.add_argument("--term", required=True)
    build.add_argument("--expires", required=True)
    build.add_argument("--visuals", action="store_true")
    build.add_argument("--model-dir", type=Path)
    read = commands.add_parser("replay")
    read.add_argument("--show", action="store_true", help="write only the verified private brief to stdout")
    for command in (build, read):
        command.add_argument("base")
        command.add_argument("project")
        command.add_argument("purpose")
        command.add_argument("--pin", required=True, help="approved item.json (capture) or manifest.json (replay) SHA-256")
    args = parser.parse_args()
    os.umask(0o077)
    start = time.monotonic()
    try:
        pin = capture(args) if args.action == "capture" else args.pin
        size = replay(args, pin)
        if args.action == "replay" and args.show:
            path = Path(args.base) / args.project / args.purpose / "evaluations/brief"
            sys.stdout.buffer.write(path.read_bytes())
            return
    except Refusal as error:
        parser.exit(1, f"refused: {error}\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError, subprocess.SubprocessError):
        parser.exit(1, "refused: unavailable or invalid local media, tools or snapshot\n")
    print(f"{args.action}: {size} bytes, {time.monotonic() - start:.3f} seconds, pin={pin}")


if __name__ == "__main__":
    main()
