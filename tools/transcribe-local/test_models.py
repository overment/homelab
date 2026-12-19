import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import models


class ModelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "model"
        full = models.MODELS["full"]
        self.model = SimpleNamespace(
            repo=full.repo,
            revision=full.revision,
            files={name: hashlib.sha256(name.encode()).hexdigest() for name in full.files},
        )

    def test_inventory(self):
        for name, model in models.MODELS.items():
            self.assertRegex(model.revision, r"^[0-9a-f]{40}$")
            if name == "whisper":
                self.assertEqual(set(model.files), {"config.json", "weights.safetensors"})
            else:
                self.assertEqual(len(model.files), 11)
                self.assertIn("model.safetensors", model.files)
            for digest in model.files.values():
                self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def fetch(self, url, target):
        name = target.relative_to(self.directory).as_posix()
        base = f"https://huggingface.co/{self.model.repo}/resolve/{self.model.revision}"
        self.assertEqual(url, f"{base}/{name}")
        target.write_text(name)

    def test_prepare_and_reverify(self):
        with patch.object(models, "download", side_effect=self.fetch) as get:
            models.prepare(self.model, self.directory)
            with self.assertRaises(FileExistsError):
                models.prepare(self.model, self.directory)
            self.assertEqual(get.call_count, 11)
        for name in self.model.files:
            with self.subTest(name=name):
                path = self.directory / name
                path.write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    models.verify(self.model, self.directory)
                path.unlink()
                with self.assertRaisesRegex(ValueError, "missing model file"):
                    models.verify(self.model, self.directory)
                path.write_text(name)
        extra = self.directory / "model-extra.safetensors"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "unexpected"):
            models.verify(self.model, self.directory)
        extra.unlink()
        weights = self.directory / "model.safetensors"
        weights.symlink_to(weights.rename(self.directory.parent / "outside"))
        with self.assertRaisesRegex(ValueError, "unexpected"):
            models.verify(self.model, self.directory)

    def test_whisper_snapshot(self):
        whisper = models.MODELS["whisper"]
        self.model = models.Model(
            whisper.repo, whisper.revision,
            hashlib.sha256(b"weights.safetensors").hexdigest(),
            hashlib.sha256(b"config.json").hexdigest(),
        )
        with patch.object(models, "download", side_effect=self.fetch) as get:
            models.prepare(self.model, self.directory)
            self.assertEqual(get.call_count, 2)
        (self.directory / "weights.safetensors").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            models.verify(self.model, self.directory)
        (self.directory / "weights.npz").touch()
        with self.assertRaisesRegex(ValueError, "unexpected"):
            models.verify(self.model, self.directory)

    def test_empty_inventory(self):
        self.model.files.clear()
        self.directory.mkdir()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            models.verify(self.model, self.directory)

    def test_failed_preparation_leaves_no_snapshot(self):
        with patch.object(models, "download", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                models.prepare(self.model, self.directory)
        self.assertFalse(self.directory.exists())
        self.model.files["model.safetensors"] = "0" * 64
        with patch.object(models, "download", side_effect=self.fetch):
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                models.prepare(self.model, self.directory)
        self.assertFalse(self.directory.exists())
