"""Operator-only first and repeat measurements of an already built transcribe-local."""

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

from local_media import MAX_SECONDS, RATE
from models import MODELS


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse diagnostics can contain paths and other arbitrary arguments.
        raise ValueError


def arguments():
    parser = Parser(prog="benchmark.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("--bin", type=Path, required=True, help="trusted absolute transcribe-local executable")
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=3900, help="seconds per pass (1-3900, default 3900)")
    parser.add_argument("clip", type=Path)
    args = parser.parse_args()
    if not (args.bin.is_absolute() and args.bin.is_file() and os.access(args.bin, os.X_OK)
            and args.model_dir.is_dir() and not args.model_dir.is_symlink() and args.clip.is_file()
            and 1 <= args.timeout <= 3900):
        raise ValueError
    return args


def measure(args, out, check_cancelled):
    command = [args.bin, "run", "--model", args.model, "--model-dir", args.model_dir.absolute(),
               "--no-fallback", "--out", out, "--", args.clip.absolute()]
    check_cancelled()
    started = time.monotonic()
    with subprocess.Popen(
        command, start_new_session=True, cwd=out.parent,
        env={"HOME": str(out.parent), "TMPDIR": str(out.parent), "PATH": os.defpath},
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as child:
        try:
            # wait4 reaps this PID and returns its usage, not the high water
            # mark across all previous children (RUSAGE_CHILDREN).
            while True:
                check_cancelled()
                pid, status, usage = os.wait4(child.pid, os.WNOHANG)
                if pid:
                    child.returncode = os.waitstatus_to_exitcode(status)
                    break
                if time.monotonic() - started >= args.timeout:
                    raise TimeoutError
                time.sleep(0.01)
        except BaseException:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)  # Include any active decoder.
            raise
    elapsed = time.monotonic() - started
    if child.returncode or usage.ru_maxrss <= 0:
        raise ValueError
    # Darwin reports bytes; Linux reports KiB.
    return elapsed, usage.ru_maxrss * (1024 if sys.platform == "linux" else 1)


def check_spans(items, key, lower, upper):
    if not isinstance(items, list) or not items:
        raise ValueError
    for item in items:
        start, end = item["start"], item["end"]
        if (type(start) not in (int, float) or type(end) not in (int, float)
                or not lower <= start < end <= upper
                or not isinstance(item[key], str) or not item[key].strip()):
            raise ValueError
        lower = end


def summarize(out, backend, elapsed, rss):
    data = json.loads((out / "transcript.json").read_text(encoding="utf-8"))
    pin = MODELS[backend]
    if not (data["backend_requested"] == data["backend_actual"] == backend and data["reason"] == "requested"
            and data["model"] == pin.repo and data["revision"] == pin.revision):
        raise ValueError
    duration = data["duration"]
    if type(duration) not in (int, float) or not 1 / RATE <= duration <= MAX_SECONDS:
        raise ValueError
    segments = data["segments"]
    check_spans(segments, "text", 0, duration)
    for segment in segments:
        check_spans(segment["words"], "word", segment["start"], segment["end"])
    text = "\n".join(segment["text"] for segment in segments)
    if data["text"] != text or (out / "transcript.txt").read_text(encoding="utf-8") != text + "\n":
        raise ValueError
    return {"elapsed_seconds": elapsed, "peak_rss_bytes": rss, "duration_seconds": duration,
            "real_time_factor": elapsed / duration, "segments": len(segments),
            "words": sum(len(segment["words"]) for segment in segments)}


def main():
    # Defer interruption until we own the child's PID. Never interrupt spawn,
    # wait4 bookkeeping or cleanup itself, even on a second signal.
    cancelled = False

    def cancel(signum, frame):
        nonlocal cancelled
        cancelled = True

    def check_cancelled():
        if cancelled:
            raise KeyboardInterrupt

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, cancel)
    failure = {"error": "invalid_input"}
    try:
        args = arguments()
        pin = MODELS[args.model]
        report = {"backend": args.model, "model": pin.repo, "revision": pin.revision}
        for label in ("first", "repeat"):
            failure = {"pass": label, "error": "run_failed"}
            with tempfile.TemporaryDirectory(prefix="speech-check-") as scratch:
                out = Path(scratch) / "out"
                elapsed, rss = measure(args, out, check_cancelled)
                check_cancelled()
                failure["error"] = "invalid_output"
                report[label] = summarize(out, args.model, elapsed, rss)
            check_cancelled()
        if report["first"]["duration_seconds"] != report["repeat"]["duration_seconds"]:
            raise ValueError
    except TimeoutError:
        failure["error"] = "timeout"
    except KeyboardInterrupt:
        failure["error"] = "interrupted"
    except Exception:
        pass  # Never emit child output, paths, transcript fields or exception details.
    else:
        print(json.dumps(report, allow_nan=False))
        return 0
    print(json.dumps(failure))
    return 1


if __name__ == "__main__":
    sys.exit(main())
