"""Select a small set of stills on the transcribe-local playback clock."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import struct
import subprocess
import time

MAX_SOURCE = 1 << 30
MAX_SECONDS = 3600
MAX_IMAGES = 12
MAX_OUTPUT = 24 << 20
WIDTH, HEIGHT = 960, 540
SAMPLES_PER_SECOND = 4
THUMB_BYTES = 32 * 18 * 3
INPUT = [
    "-max_alloc", "134217728", "-max_pixels", "16777216", "-max_streams", "32",
    "-protocol_whitelist", "fd",
    "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
    "-i", "fd:",
]


def run(source, command, timeout, budget):
    """Bound both pipes, including diagnostics from malformed files."""
    source.seek(0)
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env={"PATH": os.environ["PATH"]}) as child, selectors.DefaultSelector() as pipes:
        data, log = bytearray(), bytearray()
        try:
            pipes.register(child.stdout, selectors.EVENT_READ, data)
            pipes.register(child.stderr, selectors.EVENT_READ, log)
            while pipes.get_map():
                ready = pipes.select(deadline - time.monotonic())
                if not ready or time.monotonic() >= deadline:
                    raise ValueError("media timeout")
                for key, _ in ready:
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        pipes.unregister(key.fd)
                    budget -= len(chunk)
                    if budget < 0:
                        raise ValueError("media output limit exceeded")
                    key.data.extend(chunk)
            if child.wait(timeout=deadline - time.monotonic()):
                raise ValueError("unreadable media")
        finally:
            if child.poll() is None:
                child.kill()
    return data, log


def probe(source):
    data, errors = run(source, [
        "ffprobe", "-v", "error", *INPUT, "-select_streams", "V:0",
        "-show_entries", "format=format_name,start_time,duration:stream=index", "-of", "json",
    ], 15, 65536)
    if errors:
        raise ValueError("unreadable media")
    info = json.loads(data)
    if not info.get("streams"):
        raise ValueError("no video stream")
    header = info["format"]
    duration = float(header.get("duration", 0))
    # Like transcribe-local, count an initial gap once, even if all tracks start late.
    gap = 0
    if header["format_name"].startswith("mov,"):
        gap = max(0, float(header.get("start_time", 0)))
    if not (duration > 0 and duration + gap <= MAX_SECONDS):
        raise ValueError("unknown duration or duration limit exceeded")
    return info["streams"][0]["index"]


def decode(source, stream, sampling, scale, codec, limit, budget):
    # Each new filter graph resets the sampling clock and can change the scale
    # before FFmpeg fits the result to the first image. Mark frame zero on stderr
    # before sampling so that both passes can reject a second graph.
    marker = ("metadata=mode=add:key=graph:value=start:enable='not(n)',"
              r"metadata=mode=print:key=graph:file='pipe\:2':direct=1")
    # Ask for one extra packet: reaching -frames:v is not proof of EOF.
    data, stats = run(source, [
        "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-copyts", "-threads", "1", *INPUT,
        "-map", f"0:{stream}", "-map_metadata", "-1", "-filter_threads", "1",
        "-vf", f"{marker},{sampling},scale={scale},format=rgb24,sidedata=mode=delete",
        "-fps_mode", "passthrough", "-enc_time_base", "filter", "-frames:v", str(limit + 1),
        "-stats_mux_pre", "pipe:2", "-stats_mux_pre_fmt", "{ni} {ptsi} {tbi} {size}",
        "-threads", "1", "-c:v", codec, "-f", "image2pipe", "pipe:1",
    ], 180, budget + (limit + 1) * 64 + 128)
    lines = stats.splitlines()
    if (len(lines) < 2 or not lines[0].startswith(b"frame:0 ") or
            lines[1] != b"graph=start" or lines.count(b"graph=start") != 1):
        raise ValueError("unsupported stream change or invalid video")
    if len(lines) - 2 > limit:
        raise ValueError("frame limit or duration limit exceeded")
    offset = 0
    previous_index = previous_pts = -1
    for line in lines[2:]:  # reject even exit-zero diagnostics mixed with packet stats
        packet = re.fullmatch(rb"(\d+) (\d+) ([1-9]\d*)/([1-9]\d*) (\d+)", line)
        if not packet:
            raise ValueError("invalid video or timing")
        # fps changes output PTS. Round the input timestamp to microseconds
        # exactly as settb=AVTB does in the image pass.
        index, ticks, num, den, size = map(int, packet.groups())
        pts = (ticks * num * 1_000_000 + den // 2) // den
        if not 0 < size <= len(data) - offset:
            raise ValueError("incomplete frame")
        if index != previous_index:  # a held frame can cover many sample ticks
            if pts <= previous_pts or pts >= MAX_SECONDS * 1_000_000:
                raise ValueError("invalid timestamps or duration limit exceeded")
            yield pts, data[offset:offset + size]
            previous_index, previous_pts = index, pts
        offset += size
    if not offset or offset != len(data):
        raise ValueError("missing or incomplete video")


def similar(a, b):
    if a == b:
        return True
    total = 0
    for x, y in zip(a, b):
        delta = abs(x - y)
        total += delta
        if delta >= 32 or total >= 2 * THUMB_BYTES:
            return False
    return True


def select_frames(source, stream):
    # Round each transition and the decoded end up to the next tick. Starting
    # at zero counts any leading gap, so even a partial tick past the limit
    # produces the extra packet that decode rejects.
    limit = MAX_SECONDS * SAMPLES_PER_SECOND
    sampling = f"fps={SAMPLES_PER_SECOND}:start_time=0:round=up"
    changes = []
    for pts, pixels in decode(source, stream, sampling, "32:18:flags=area", "rawvideo",
                              limit, (limit + 1) * THUMB_BYTES):
        if len(pixels) != THUMB_BYTES:
            raise ValueError("invalid thumbnail")
        if max(pixels) > 16 and (not changes or not similar(pixels, changes[-1][1])):
            changes.append((pts, pixels))
    if not changes:
        return {}

    # Cover the timeline before filling spare slots. Never repeat an earlier slide.
    start = changes[0][0]
    span = changes[-1][0] - start + 1
    windows = set()
    chosen = {}
    reasons = {}
    for reason in ("interval", "extra-change"):
        for pts, pixels in changes:
            window = (pts - start) * MAX_IMAGES // span
            if reason == "interval" and window in windows:
                continue
            if any(similar(pixels, old) for old in chosen.values()):
                continue
            chosen[pts] = pixels
            reasons[pts] = "first-visible" if pts == start else reason
            windows.add(window)
            if len(chosen) == MAX_IMAGES:
                return reasons
    return reasons


def extract(source):
    before = os.fstat(source.fileno())
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_SOURCE:
        raise ValueError("expected a nonempty local file up to 1 GiB")
    stream = probe(source)
    source.seek(0)
    digest = hashlib.file_digest(source, "sha256").hexdigest()
    selected = select_frames(source, stream)
    files = {}
    frames = []
    if selected:
        selection = "+".join(f"eq(pts,{pts})" for pts in sorted(selected))
        scale = f"{WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:reset_sar=1"
        sampling = f"settb=AVTB,select='{selection}'"
        for pts, png in decode(source, stream, sampling, scale, "png", len(selected), MAX_OUTPUT):
            if pts not in selected or not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("unexpected frame")
            width, height = struct.unpack_from(">II", png, 16)
            if not (0 < width <= WIDTH and 0 < height <= HEIGHT):
                raise ValueError("invalid image dimensions")
            name = f"frame-{len(frames) + 1:02}.png"
            files[name] = png
            frames.append({
                "file": name, "sourceUs": pts, "frameMs": pts // 1000, "reason": selected[pts],
                "width": width, "height": height, "bytes": len(png),
                "sha256": hashlib.sha256(png).hexdigest(),
            })
    after = os.fstat(source.fileno())
    if (len(frames) != len(selected) or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns):
        raise ValueError("source or frame selection changed")
    manifest = {
        "version": 1, "profile": "video-frames-v1", "sourceSha256": digest,
        "streamIndex": stream, "frames": frames,
    }
    files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    if sum(map(len, files.values())) > MAX_OUTPUT:
        raise ValueError("output limit exceeded")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new private output directory")
    parser.add_argument("video", type=Path, help="local MOV, MP4, Matroska or WebM")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.out.exists():
            raise ValueError("output directory must be new")
        if not args.video.is_file():
            raise ValueError("expected a local file")
        with args.video.open("rb") as source:
            files = extract(source)
        args.out.mkdir()
        try:
            for name, data in files.items():  # manifest last
                with (args.out / name).open("xb") as target:
                    target.write(data)
        except BaseException:
            shutil.rmtree(args.out)
            raise
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired, struct.error) as error:
        message = str(error) if type(error) is ValueError else "cannot read video or write new directory"
        parser.exit(1, f"video-frames: {message}\n")


if __name__ == "__main__":
    main()
