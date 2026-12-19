import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import video_frames as video

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "transcribe-local"))
import local_media


class VideoFramesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "out"

    def generate(self, name, *options):
        path = self.root / name
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *options, path], check=True)
        return path

    def cli(self, path, out=None, *, failure=False):
        command = ([os.environ["VIDEO_FRAMES"]] if "VIDEO_FRAMES" in os.environ else
                   [sys.executable, "-I", "-S", "-B", video.__file__])
        out = out or self.out
        result = subprocess.run([*command, "--out", out, path], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 1 if failure else 0, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(os.fsencode(self.root), result.stderr)
        if failure:
            return result.stderr
        self.assertEqual(result.stderr, b"")
        return json.loads((out / "manifest.json").read_bytes())

    def test_silent_variable_rate_slides(self):
        # Black, red twice, black, blue twice, then the red slide again.
        path = self.generate(
            "private slides.mkv", "-f", "lavfi", "-i",
            "color=black:s=320x180:r=10:d=4,"
            "drawbox=color=red:t=fill:enable='between(n,3,14)+gte(n,30)',"
            "drawbox=color=blue:t=fill:enable='between(n,17,28)',"
            "drawbox=x=30:y=20:w=90:h=40:t=fill:color=white:enable='not(eq(n,0)+eq(n,15))',"
            "select='eq(n,0)+eq(n,3)+eq(n,9)+eq(n,15)+eq(n,18)+eq(n,23)+eq(n,30)'",
            "-fps_mode", "passthrough", "-c:v", "ffv1",
        )
        manifest = self.cli(path)
        again = self.root / "again"
        self.assertEqual(self.cli(path, again), manifest)
        self.assertEqual(manifest["sourceSha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertNotIn(path.name, json.dumps(manifest))
        self.assertEqual(manifest["streamIndex"], 0)
        frames = manifest["frames"]
        self.assertEqual([(f["sourceUs"], f["frameMs"], f["reason"]) for f in frames], [
            (300000, 300, "first-visible"), (1800000, 1800, "interval"),
        ])
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o700)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                         ["frame-01.png", "frame-02.png", "manifest.json"])
        for p in self.out.iterdir():
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
            self.assertEqual(p.read_bytes(), (again / p.name).read_bytes())
        for frame, channel in zip(frames, (0, 2)):
            image = self.out / frame["file"]
            data = image.read_bytes()
            self.assertEqual((frame["width"], frame["height"]), (960, 540))
            self.assertEqual(frame["bytes"], len(data))
            self.assertEqual(frame["sha256"], hashlib.sha256(data).hexdigest())
            pixel = subprocess.check_output([
                "ffmpeg", "-v", "error", "-i", image, "-vf", "crop=1:1:0:0",
                "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
            ])
            self.assertGreater(pixel[channel], 240)

    def test_short_black_frames_do_not_hide_held_slides(self):
        path = self.generate(
            "held.mp4", "-f", "lavfi", "-i",
            "color=black:s=64x64:r=10:d=10.3,"
            "drawbox=color=red:t=fill:enable='eq(n,1)',"
            "drawbox=color=blue:t=fill:enable='eq(n,52)',"
            "select='eq(n,0)+eq(n,1)+eq(n,51)+eq(n,52)+eq(n,102)'",
            "-fps_mode", "passthrough", "-c:v", "libx264", "-bf", "0",
        )
        frames = self.cli(path)["frames"]
        self.assertEqual([frame["sourceUs"] for frame in frames], [100000, 5200000])

    def test_same_clock_as_transcript_even_when_all_tracks_start_late(self):
        for ext in ("mov", "mkv"):
            with self.subTest(ext=ext):
                path = self.generate(
                    "late." + ext, "-itsoffset", "2.5", "-f", "lavfi", "-i", "sine=d=1",
                    "-itsoffset", "2", "-f", "lavfi", "-i",
                    "color=black:s=80x120:r=4:d=2,drawbox=color=yellow:t=fill:enable='gte(t,0.5)'",
                    "-map", "0:a", "-map", "1:v", "-c:v", "mpeg4", "-c:a", "pcm_s16le",
                )
                result = self.cli(path, self.root / ext)
                self.assertEqual(result["streamIndex"], 1)
                frame, = result["frames"]
                self.assertEqual(frame["sourceUs"], 2500000)
                self.assertEqual((frame["width"], frame["height"]), (360, 540))
                # Same file and the actual transcript decoder, without a model.
                pcm = local_media.decode(path, 0)
                offset = frame["sourceUs"] * local_media.RATE * 2 // 1_000_000
                self.assertFalse(any(pcm[:offset - 100]))
                self.assertTrue(any(pcm[offset + 100:offset + 1000]))
                with patch.object(video, "MAX_SECONDS", 4), path.open("rb") as source:
                    self.assertEqual(video.probe(source), 1)
                with patch.object(video, "MAX_SECONDS", 3), path.open("rb") as source:
                    with self.assertRaisesRegex(ValueError, "duration limit"):
                        video.probe(source)

    def test_early_change_and_submillisecond_offsets(self):
        path = self.generate(
            "fractional.mp4", "-f", "lavfi", "-i",
            "color=red:s=64x64:r=30000/1001:d=10,"
            "drawbox=color=blue:t=fill:enable='gte(n,8)',"
            "drawbox=color=yellow:t=fill:enable='gte(n,280)'",
            "-c:v", "mpeg4",
        )
        # The first ticks showing blue and yellow are 0.5 and 9.5 seconds.
        # Cite the frames on screen then (14 and 284 at 30000/1001 fps).
        first, early, last = self.cli(path)["frames"]
        self.assertEqual(first["sourceUs"], 0)
        self.assertEqual((early["sourceUs"], early["frameMs"], early["reason"]),
                         (467133, 467, "extra-change"))
        self.assertEqual(last["sourceUs"], 9476133)

    def test_black_only_has_no_evidence(self):
        path = self.generate("black.mp4", "-f", "lavfi", "-i", "color=d=1:s=64x64", "-c:v", "mpeg4")
        self.assertEqual(self.cli(path)["frames"], [])
        self.assertEqual(list(self.out.iterdir()), [self.out / "manifest.json"])

    def test_dense_changes_are_bounded_and_cover_the_clip(self):
        path = self.generate("busy.mkv", "-f", "lavfi", "-i", "testsrc2=s=128x72:r=10:d=12", "-c:v", "ffv1")
        frames = self.cli(path)["frames"]
        self.assertEqual(len(frames), 12)
        times = [f["sourceUs"] for f in frames]
        self.assertEqual(times[0], 0)
        self.assertGreaterEqual(times[-1], 10_000_000)
        self.assertTrue(all(b - a >= 250000 for a, b in zip(times, times[1:])))
        self.assertLessEqual(sum(p.stat().st_size for p in self.out.iterdir()), video.MAX_OUTPUT)

    def test_refuse_source_and_output_over_budget_and_overwrite(self):
        path = self.generate("clip.mkv", "-f", "lavfi", "-i", "color=yellow:s=64x64:d=1", "-c:v", "ffv1")
        with path.open("rb") as source:
            with patch.object(video, "MAX_SOURCE", path.stat().st_size - 1):
                with self.assertRaisesRegex(ValueError, "local file"):
                    video.extract(source)
            size = sum(map(len, video.extract(source).values()))
            with patch.object(video, "MAX_OUTPUT", size - 1):
                with self.assertRaisesRegex(ValueError, "output limit"):
                    video.extract(source)
            with patch.object(video, "MAX_OUTPUT", 1):
                with self.assertRaisesRegex(ValueError, "output limit"):
                    video.extract(source)
        self.assertEqual(list(self.root.iterdir()), [path])
        self.out.mkdir()
        marker = self.out / "manifest.json"
        marker.write_bytes(b"keep")
        self.cli(path, failure=True)
        self.assertEqual(marker.read_bytes(), b"keep")

    def test_duration_limit_even_with_false_header(self):
        path = self.generate("late.mkv", "-itsoffset", "3600", "-f", "lavfi", "-i",
                             "color=yellow:s=64x64:d=1", "-c:v", "ffv1")
        self.assertIn(b"duration limit", self.cli(path, failure=True))
        with patch.object(video, "probe", return_value=0), path.open("rb") as source:
            with self.assertRaisesRegex(ValueError, "duration limit"):
                video.extract(source)
        self.assertFalse(self.out.exists())

    def test_unsampled_final_frame_runs_past_duration_limit(self):
        path = self.generate(
            "overrun.mkv", "-f", "lavfi", "-i", "color=red:s=64x64:r=10:d=0.2",
            "-c:v", "ffv1", "-bsf:v", "setts=duration='if(eq(N,1),40000,1)'",
        )
        # Shorten only the Matroska Duration element, not the last frame's 4000 s hold.
        data = path.read_bytes()
        duration = b"\x44\x89\x88" + struct.pack(">d", 4_000_100)
        self.assertEqual(data.count(duration), 1)
        path.write_bytes(data.replace(duration, duration[:3] + struct.pack(">d", 3_600_000)))
        with path.open("rb") as source:
            self.assertEqual(video.probe(source), 0)
        self.assertIn(b"duration limit", self.cli(path, failure=True))
        self.assertFalse(self.out.exists())

    def test_decoded_end_includes_leading_gap_and_partial_sample_period(self):
        # Neither frame starts on a sample tick. Only the last hold differs.
        for duration in (100, 101):
            with self.subTest(duration=duration):
                path = self.generate(
                    f"tail-{duration}.mkv", "-itsoffset", "3599.899", "-f", "lavfi", "-i",
                    "color=yellow:s=64x64:r=1000:d=0.002", "-c:v", "ffv1",
                    "-bsf:v", f"setts=duration='if(eq(N,1),{duration},1)'",
                )
                with patch.object(video, "probe", return_value=0), path.open("rb") as source:
                    if duration == 100:  # exactly one hour
                        frame, = json.loads(video.extract(source)["manifest.json"])["frames"]
                        self.assertEqual(frame["sourceUs"], 3_599_899_000)
                    else:  # one millisecond over
                        with self.assertRaisesRegex(ValueError, "duration limit"):
                            video.extract(source)

    def test_resolution_changes_cannot_reset_sampling_or_distort_images(self):
        def slide(size, color, frames):
            return subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                f"color={color}:s={size}:r=10", "-frames:v", str(frames),
                "-c:v", "libx264", "-preset", "ultrafast", "-f", "h264", "pipe:1",
            ])

        raw = self.root / "slides.h264"
        raw.write_bytes(slide("320x180", "red", 5) + slide("180x320", "blue", 5))
        path = self.generate("turn.mkv", "-r", "10", "-i", raw, "-c:v", "copy")
        self.assertIn(b"stream change", self.cli(path, failure=True))
        self.assertFalse(self.out.exists())

        # At a one-second limit, five graph starts 100 ms apart used to fill the
        # entire sample budget before the final slide and its overrun were read.
        pair = slide("64x64", "red", 1) + slide("96x64", "blue", 1)
        raw.write_bytes(pair * 3 + slide("64x64", "yellow", 10))
        path = self.generate("rapid.mkv", "-r", "10", "-i", raw, "-c:v", "copy")
        with patch.object(video, "MAX_SECONDS", 1), patch.object(video, "probe", return_value=0):
            with path.open("rb") as source, self.assertRaisesRegex(ValueError, "stream change|limit"):
                video.extract(source)

    def test_exhausted_frame_budget_is_not_eof(self):
        path = self.generate("dense.mkv", "-f", "lavfi", "-i", "color=s=64x64:r=10:d=1", "-c:v", "ffv1")
        # Force every frame through selection, including the spare overrun slot.
        with path.open("rb") as source, self.assertRaisesRegex(ValueError, "frame limit"):
            list(video.decode(source, 0, "select=1", "32:18", "rawvideo", 5, 6 * video.THUMB_BYTES))

    def test_no_video_malformed_and_non_local(self):
        audio = self.generate("audio.mkv", "-f", "lavfi", "-i", "sine=d=1", "-c:a", "pcm_s16le")
        self.assertIn(b"no video stream", self.cli(audio, failure=True))
        truncated = self.generate("cut.mkv", "-f", "lavfi", "-i", "testsrc2=d=3:s=64x64", "-c:v", "ffv1")
        data = truncated.read_bytes()
        truncated.write_bytes(data[:len(data) // 2])  # header intact, packets missing
        self.cli(truncated, failure=True)
        invalid = self.root / "bad.mp4"
        for data in (b"", b"not a movie", b"#EXTM3U\n#EXTINF:2,\nmissing.mp4\n", audio.read_bytes()[:64]):
            invalid.write_bytes(data)
            self.cli(invalid, failure=True)
        for path in (self.root, self.root / "missing", "https://example.invalid/clip.mp4"):
            self.cli(path, failure=True)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
