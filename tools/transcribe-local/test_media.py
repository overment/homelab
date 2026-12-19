import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import local_media as media


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def generate(self, name, *options):
        path = self.root / name
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *options, path], check=True)
        return path

    def test_select_delayed_audio_in_video(self):
        path = self.generate(
            "two tracks.mov", "-f", "lavfi", "-i", "color=d=4:size=64x64",
            "-f", "lavfi", "-i", "anullsrc=d=4", "-itsoffset", "2",
            "-f", "lavfi", "-i", "sine=d=1", "-map", "0:v", "-map", "1:a", "-map", "2:a",
            "-c:v", "mpeg4", "-c:a", "pcm_s16le",
        )
        self.assertEqual(media.decode(path, 0), bytes(4 * 32000))
        pcm = media.decode(path, 1)
        self.assertEqual(len(pcm), 3 * 32000)
        # Allow the resampler a few samples either side of the transition.
        self.assertFalse(any(pcm[:63900]))
        self.assertTrue(any(pcm[64100:]))
        # FFmpeg can wrap oversized indices back to the two real tracks.
        for stream in (-1, 2, 2**32, 2**32 + 1):
            with self.assertRaises(ValueError):
                media.decode(path, stream)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_movie_with_all_tracks_delayed(self):
        path = self.generate(
            "late.mov", "-itsoffset", "2", "-f", "lavfi", "-i", "color=d=3:size=64x64",
            "-itsoffset", "3", "-f", "lavfi", "-i", "sine=d=1",
            "-c:v", "mpeg4", "-c:a", "pcm_s16le",
        )
        # The movie ends at 5s, but the selected audio ends at 4s.
        with patch.object(media, "MAX_SECONDS", 5):
            pcm = media.decode(path, 0)
        self.assertEqual(len(pcm), 4 * 32000)
        self.assertFalse(any(pcm[:95900]))
        self.assertTrue(any(pcm[96100:97000]))
        with patch.object(media, "MAX_SECONDS", 4):
            with self.assertRaisesRegex(ValueError, "media exceeds"):
                media.decode(path, 0)

    def test_matroska_duration_already_includes_the_leading_gap(self):
        path = self.generate(
            "late.mkv", "-itsoffset", "3", "-f", "lavfi", "-i", "sine=d=1", "-c:a", "pcm_s16le",
        )
        with patch.object(media, "MAX_SECONDS", 4):
            self.assertEqual(len(media.decode(path, 0)), 4 * 32000)

    def test_mp3_encoder_delay_is_not_a_leading_gap(self):
        path = self.generate("tone.mp3", "-f", "lavfi", "-i", "sine=d=1")
        with patch.object(media, "MAX_SECONDS", 1):
            self.assertEqual(len(media.decode(path, 0)), 32000)

    def test_mp3_bitrate_estimate_is_not_a_declared_duration(self):
        # Without a Xing header the initial silence makes the VBR estimate
        # overstate the actual playback time by several seconds.
        path = self.generate(
            "estimate.mp3", "-f", "lavfi", "-i", "sine=d=5,adelay=3000",
            "-q:a", "1", "-write_xing", "0",
        )
        self.assertAlmostEqual(len(media.decode(path, 0)) / 32000, 8, delta=0.1)

    def test_flac_missing_a_whole_frame(self):
        path = self.generate("clip.flac", "-f", "lavfi", "-i", "sine=d=1")
        offsets = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "packet=pos", "-of", "csv=p=0", path,
        ]).splitlines()
        with path.open("r+b") as stream:
            stream.truncate(int(offsets[-1]))
        with self.assertRaisesRegex(ValueError, "incomplete audio"):
            media.decode(path, 0)

    def test_gap_is_not_removed(self):
        path = self.generate(
            "gap.mkv", "-f", "lavfi", "-i", "sine=d=3", "-af", r"aselect=not(between(t\,1\,2))",
            "-c:a", "pcm_s16le",
        )
        pcm = media.decode(path, 0)
        self.assertAlmostEqual(len(pcm) / 32000, 3, delta=0.002)
        self.assertFalse(any(pcm[34000:62000]))
        self.assertTrue(any(pcm[66000:]))

    def test_duration_and_decoded_space_limits(self):
        path = self.generate("clip.flac", "-f", "lavfi", "-i", "sine=d=2", "-ac", "2")
        with patch.object(media, "MAX_SECONDS", 2):
            self.assertEqual(len(media.decode(path, 0)), 64000)
        with patch.object(media, "MAX_SECONDS", 1):
            with self.assertRaisesRegex(ValueError, "media exceeds"):
                media.decode(path, 0)
            # Missing duration metadata must not allow a silent truncation.
            real_run = subprocess.run

            def unknown_duration(cmd, **kwargs):
                if cmd[0] == "ffprobe":
                    return subprocess.CompletedProcess(cmd, 0, stdout=b'{"format":{"format_name":"flac"}}')
                return real_run(cmd, **kwargs)

            with patch.object(subprocess, "run", side_effect=unknown_duration):
                with self.assertRaisesRegex(ValueError, "audio exceeds"):
                    media.decode(path, 0)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_no_audio_and_non_media(self):
        video = self.generate("silent.mp4", "-f", "lavfi", "-i", "color=d=1:size=64x64", "-c:v", "mpeg4")
        playlist = self.root / "playlist.m3u8"
        playlist.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nmissing.mp3\n")
        for path in (video, playlist, self.root, self.root / "missing"):
            with self.assertRaises(ValueError):
                media.decode(path, 0)
