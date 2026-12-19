"""Decode one local audio track onto the media playback timeline."""

import json
import os
import stat
import subprocess

RATE = 16000
MAX_SECONDS = 3600
MAX_DIAGNOSTICS = 4096
# Only self-contained formats. fd: is seekable on regular files (unlike pipe:).
INPUT = [
    "-max_alloc", "134217728",
    "-protocol_whitelist", "fd",
    "-format_whitelist", "wav,mp3,flac,ogg,aac,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
    "-i", "fd:",
]


def decode(path, stream, *, dir_fd=None):
    # FFmpeg stores the stream specifier in a signed int and can wrap it.
    if not 0 <= stream < 2**31:
        raise ValueError("audio stream index out of range")
    try:
        expected = os.stat(path, dir_fd=dir_fd)
    except OSError:
        raise ValueError("expected a local file") from None
    if not stat.S_ISREG(expected.st_mode):
        raise ValueError("expected a local file")
    # A replacement FIFO must not block the open before we can check it.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as source:
        if not os.path.samestat(expected, os.fstat(fd)):
            raise ValueError("recording changed before decoding")

        def read(command, timeout):
            source.seek(0)
            # Even with -xerror a demuxer can log an error and exit 0. A
            # nonblocking pipe bounds diagnostics without stalling the child.
            reader, writer = os.pipe()
            with os.fdopen(reader, "rb") as errors:
                with os.fdopen(writer, "wb") as log:
                    os.set_blocking(writer, False)
                    result = subprocess.run(
                        command, stdin=source, stdout=subprocess.PIPE, stderr=log,
                        env={"PATH": os.environ["PATH"]}, timeout=timeout,
                    )
                diagnostics = errors.read(MAX_DIAGNOSTICS)
                if result.returncode or len(diagnostics) == MAX_DIAGNOSTICS:
                    raise ValueError("unreadable media or missing audio stream")
            return result.stdout, diagnostics

        probe, warnings = read([
            "ffprobe", "-v", "level+warning", *INPUT,
            "-show_entries", "format=format_name,start_time,duration", "-of", "json",
        ], 15)
        # The pinned MP3 demuxer reports a truncated Xing file as a warning.
        failures = (b"[error]", b"[fatal]", b"[panic]", b"filesize and duration do not match")
        if any(tag in warnings for tag in failures):
            raise ValueError("unreadable media")
        info = json.loads(probe)["format"]
        container = info["format_name"].split(",")[0]
        duration = float(info.get("duration", 0))
        # MOV reports the span from the first track, not from movie time zero.
        # Matroska already counts any leading gap in its duration.
        if container == "mov":
            duration += max(0, float(info.get("start_time", 0)))
        if duration > MAX_SECONDS:
            raise ValueError("media exceeds duration limit")

        # Never trust the header for the space bound. Decode one extra sample to
        # distinguish an overrun from an exact fit. No scratch file is needed.
        limit = RATE * MAX_SECONDS
        # Keep movie timestamps even when every track starts late. Standalone
        # audio can start at a codec delay (e.g. MP3), not a playback gap.
        origin = [] if container in ("mov", "matroska") else ["-start_at_zero"]
        pcm, errors = read([
            "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-copyts", *origin, *INPUT,
            "-map", f"0:a:{stream}", "-ac", "1", "-ar", str(RATE),
            "-af", f"aresample={RATE}:async=1:first_pts=0:min_hard_comp=0.001,atrim=end_sample={limit + 1}",
            "-fs", str(2 * (limit + 1)), "-f", "s16le", "pipe:1",
        ], 120)
    if errors:
        raise ValueError("unreadable media or missing audio stream")
    # Smaller cuts can escape the MP3 warning. Allow one sample of rounding
    # for declared audio lengths. Exclude bitrate estimates and video.
    if container in ("mp3", "flac") and b"Estimating duration from bitrate" not in warnings:
        if len(pcm) // 2 + 1 < duration * RATE:
            raise ValueError("unreadable media: incomplete audio")
    if not pcm or len(pcm) % 2:
        raise ValueError("empty or invalid audio")
    if len(pcm) > 2 * limit:
        raise ValueError("audio exceeds duration limit")
    return pcm


def waveform(pcm):
    import numpy as np

    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
