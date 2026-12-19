import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import suppress
from pathlib import Path

from models import MODELS


# The synthetic clip contains the two replies. Never find a CLI or a model on the host.
STAND_IN = r'''
import json, os, stat, sys, time
from pathlib import Path

clip = Path(sys.argv[-1])
log = clip.parent / "calls"
out = Path(sys.argv[sys.argv.index("--out") + 1])
index = len(log.read_text().splitlines()) if log.exists() else 0
with log.open("a") as f:
    print(json.dumps([os.getpid(), stat.S_IMODE(out.parent.stat().st_mode), sys.argv[1:]]), file=f)
print("sensitive stdout", clip, flush=True)
print("sensitive stderr", out, file=sys.stderr, flush=True)
reply = json.loads(clip.read_text())[index]
out.mkdir()
(out / "transcript.txt").write_text(reply["text"] + "\n")
if reply.get("fail"):
    sys.exit(7)
if reply.get("stall"):
    time.sleep(20)
if reply.get("allocate"):
    extra = b"x" * (32 * 1024 * 1024)
(out / "transcript.json").write_text("sensitive malformed JSON" if reply.get("malformed") else json.dumps(reply))
'''


def reply():
    pin = MODELS["nano"]
    text = "sensitive speech"
    return {
        "backend_requested": "nano", "backend_actual": "nano", "reason": "requested",
        "model": pin.repo, "revision": pin.revision, "duration": 2.5, "text": text,
        "segments": [{"start": 0, "end": 2, "text": text,
                      "words": [{"start": 0.1, "end": 1, "word": text}]}],
    }


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.bin = self.root / "transcribe-local"
        self.bin.write_text(f"#!{sys.executable} -I\n" + STAND_IN)
        self.bin.chmod(0o700)
        self.model = self.root / "sensitive snapshot"
        self.model.mkdir()
        self.clip = self.root / "sensitive clip.wav"
        self.log = self.root / "calls"
        self.args = ["--bin", self.bin, "--model", "nano", "--model-dir", self.model, self.clip]

    def invoke(self, *replies, args=None, failure=None):
        self.log.unlink(missing_ok=True)
        self.clip.write_text(json.dumps(replies))
        result = subprocess.run(
            [sys.executable, "-B", "-E", "-S", Path(__file__).with_name("benchmark.py").absolute(),
             *(args or self.args)], cwd=self.root, timeout=10, capture_output=True, text=True,
            env={"HOME": str(self.root), "TMPDIR": str(self.root), "PATH": str(self.root)},
        )
        self.assertEqual(result.stderr, "")
        self.assertNotIn("sensitive", result.stdout)
        self.assertNotIn(str(self.root), result.stdout)
        self.assertEqual(result.returncode, int(failure is not None))
        report = json.loads(result.stdout)
        if failure:
            self.assertEqual(report, failure)
        self.calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        self.assertEqual(len(self.calls), len(replies))
        self.assertEqual(set(self.root.iterdir()), {self.clip, self.model, self.bin} | ({self.log} if replies else set()))
        for _, mode, argv in self.calls:
            self.assertEqual(mode, 0o700)
            out = Path(argv[argv.index("--out") + 1])
            self.assertEqual(out.parent.parent, self.root)
            self.assertFalse(out.parent.exists())
            self.assertEqual(argv, ["run", "--model", "nano", "--model-dir", str(self.model),
                                    "--no-fallback", "--out", str(out), "--", str(self.clip)])
        return report

    def test_two_fresh_processes_and_independent_peaks(self):
        report = self.invoke(dict(reply(), allocate=True), reply(), args=[*self.args[:-1], "--", self.clip])
        (first, _, a), (second, _, b) = self.calls
        self.assertNotEqual(first, second)
        self.assertNotEqual(a[a.index("--out") + 1], b[b.index("--out") + 1])
        self.assertEqual(set(report), {"backend", "model", "revision", "first", "repeat"})
        self.assertEqual(report["backend"], "nano")
        self.assertEqual(report["model"], MODELS["nano"].repo)
        self.assertEqual(report["revision"], MODELS["nano"].revision)
        for run in (report["first"], report["repeat"]):
            self.assertEqual(set(run), {"peak_rss_bytes", "elapsed_seconds", "duration_seconds",
                                        "real_time_factor", "segments", "words"})
            self.assertGreater(run["peak_rss_bytes"], 0)
            self.assertGreater(run["elapsed_seconds"], 0)
            self.assertEqual(run["duration_seconds"], 2.5)
            self.assertEqual(run["real_time_factor"], run["elapsed_seconds"] / 2.5)
            self.assertEqual((run["segments"], run["words"]), (1, 1))
        self.assertGreater(report["first"]["peak_rss_bytes"], report["repeat"]["peak_rss_bytes"] + 8 * 1024**2)

    def test_refuse_relative_executable_missing_inputs_and_bad_arguments_privately(self):
        for args in (["--bin", self.bin.name, *self.args[2:]], self.args[:-1],
                     self.args + ["--sensitive"], self.args + ["--timeout", "0"],
                     [*self.args[:-2], self.root / "missing", self.clip]):
            with self.subTest(args=args):
                self.invoke(args=args, failure={"error": "invalid_input"})

    def test_failure_and_timeout_remove_partial_output(self):
        self.invoke(dict(reply(), fail=True), failure={"pass": "first", "error": "run_failed"})
        self.invoke(reply(), dict(reply(), stall=True), args=self.args + ["--timeout", "1"],
                    failure={"pass": "repeat", "error": "timeout"})

    def test_cancellation_reaps_the_stalled_child_and_removes_private_files(self):
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            with self.subTest(signal=sig):
                self.log.unlink(missing_ok=True)
                self.clip.write_text(json.dumps([dict(reply(), stall=True)]))
                command = [sys.executable, '-BES', Path(__file__).with_name('benchmark.py').absolute(), *self.args]
                with subprocess.Popen(command, cwd=self.root, env={'HOME': str(self.root), 'TMPDIR': str(self.root)},
                                      text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as parent:
                    child = None
                    try:
                        deadline = time.monotonic() + 5
                        while not list(self.root.glob('speech-check-*/out/transcript.txt')):
                            self.assertIsNone(parent.poll())
                            self.assertLess(time.monotonic(), deadline)
                            time.sleep(0.01)
                        child, _, argv = json.loads(self.log.read_text())
                        scratch = Path(argv[argv.index('--out') + 1]).parent
                        parent.send_signal(sig)
                        stdout, stderr = parent.communicate(timeout=5)
                        self.assertEqual(parent.returncode, 1)
                        self.assertEqual(stderr, '')
                        self.assertEqual(json.loads(stdout), {'pass': 'first', 'error': 'interrupted'})
                        self.assertFalse(scratch.exists())
                        with self.assertRaises(ProcessLookupError):
                            os.kill(child, 0)
                        child = None
                    finally:
                        if child is not None:
                            with suppress(ProcessLookupError):
                                os.killpg(child, signal.SIGKILL)
                        if parent.poll() is None:
                            parent.kill()

    def test_reject_fallback_or_wrong_pin_even_on_repeat(self):
        for key in ("backend_requested", "backend_actual", "reason", "model", "revision"):
            with self.subTest(key=key):
                self.invoke(reply(), dict(reply(), **{key: "sensitive mismatch"}),
                            failure={"pass": "repeat", "error": "invalid_output"})

    def test_reject_invalid_or_empty_speech_measurements(self):
        outside = reply()
        outside["segments"][0]["words"][0]["end"] = 2.1
        for bad in (outside, dict(reply(), malformed=True), dict(reply(), duration=True),
                    dict(reply(), duration=float("nan")),
                    dict(reply(), duration=1), dict(reply(), text="", segments=[]), dict(reply(), text="other")):
            with self.subTest(bad=bad):
                self.invoke(bad, failure={"pass": "first", "error": "invalid_output"})
        self.invoke(reply(), dict(reply(), duration=3), failure={"pass": "repeat", "error": "invalid_output"})
