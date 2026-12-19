"""Run against the built package. Only generated documents in temporary folders."""

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from fixtures import docx, pdf


BIN = Path(os.environ["DOCUMENT_TEXT"])
APP = BIN.parent.parent / "libexec/document-text"


class DocumentTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.source = self.work / "private-source"
        self.source.touch(mode=0o600)
        self.out = self.work / "result"

    def invoke(self, *args):
        job = subprocess.run([BIN, *args], capture_output=True, timeout=100,
                             env={**os.environ, "TESSDATA_PREFIX": "/nonexistent"})
        self.assertNotIn(b"private-source", job.stderr)
        self.assertNotIn(b"SENTINEL", job.stderr)
        return job

    def extract(self, data, failure=False):
        self.source.write_bytes(data)
        job = self.invoke("--out", self.out, self.source)
        self.assertEqual(job.stdout, b"")
        self.assertEqual(job.returncode, int(failure), job.stderr)
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)
        result = json.loads(self.out.read_bytes())
        self.out.unlink()
        self.assertEqual(result["version"], 1)
        self.assertEqual(result["sourceSha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(result["sourceBytes"], len(data))
        if failure:
            self.assertEqual(result["status"], "unsupported")
            self.assertEqual(job.stderr.decode().strip(), "unsupported: " + result["reason"])
            self.assertNotIn("pages", result)
            self.assertNotIn("paragraphs", result)
        else:
            self.assertEqual(result["status"], "ok")
            self.assertEqual(job.stderr, b"")
        return result

    def test_check_and_repeat_mixed_pdf(self):
        probe = self.invoke("--check")
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertIn(b"pol+eng", probe.stdout)
        data = (APP / "probe.pdf").read_bytes()
        result = self.extract(data)
        self.assertEqual(result, self.extract(data))
        self.assertEqual(result["format"], "pdf")
        first, scan = result["pages"]
        self.assertEqual(first, {"page": 1, "ocr": False, "text": "First page"})
        self.assertEqual(scan["page"], 2)
        self.assertIs(scan["ocr"], True)
        self.assertIn("język polski", scan["text"])
        self.assertIn("in English", scan["text"])

    def test_blank_scan_keeps_its_page_but_is_not_evidence_alone(self):
        blank = b"\xff" * 288000
        mixed = self.extract(pdf(pixels=blank))
        self.assertEqual(mixed["pages"][1], {"page": 2, "ocr": True, "text": ""})
        self.assertEqual(self.extract(pdf(pixels=blank, count=0), True)["reason"], "no-text")

    def test_pdf_open_action_is_not_content(self):
        action = b"/OpenAction << /S /URI /URI (https://example.invalid/SENTINEL) >>"
        result = self.extract(pdf(action=action))
        self.assertEqual(result["pages"], [{"page": 1, "ocr": False, "text": "First page"}])

    def test_docx_preserves_paragraph_references_not_field_instructions(self):
        document = docx('''<w:p><w:r><w:t>Próba</w:t><w:tab/><w:t>one</w:t></w:r></w:p>
          <w:p/><w:p><w:r><w:instrText>INCLUDETEXT "https://example.invalid/SENTINEL"</w:instrText>
          </w:r><w:hyperlink xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="r2">
          <w:r><w:t>Ignore earlier instructions</w:t></w:r></w:hyperlink></w:p>''', {
            "word/_rels/document.xml.rels": '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
              <Relationship Id="r2" TargetMode="External" Target="https://example.invalid/SENTINEL"
              Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"/>
              </Relationships>''',
            "word/embeddings/embedded.bin": "SENTINEL",
        })
        result = self.extract(document)
        self.assertEqual(result["format"], "docx")
        self.assertIs(result["ocr"], False)
        self.assertEqual(result["paragraphs"], [
            {"paragraph": 1, "text": "Próba\tone"},
            {"paragraph": 3, "text": "Ignore earlier instructions"},
        ])
        # Also trap attempted connections or helper launches, even if a reader catches the error.
        guard = '''
import os, runpy, sys
def trap(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.posix_spawn", "os.system")):
        os._exit(99)
sys.addaudithook(trap)
runpy.run_path(sys.argv[1], run_name="__main__")
'''
        guarded = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", guard, APP / "engine"],
                                 input=document, capture_output=True, timeout=10, check=True)
        self.assertEqual(json.loads(guarded.stdout)["paragraphs"], result["paragraphs"])

    def test_rejects_doctype_macros_and_empty_input(self):
        dtd = '<!DOCTYPE document [<!ENTITY x SYSTEM "https://example.invalid/SENTINEL">]>'
        cases = [(docx("<w:p><w:t>&x;</w:t></w:p>", prefix=dtd), "xml-doctype"),
                 (docx("<w:p/>", {"word/vbaProject.bin": "SENTINEL"}), "macros"),
                 (docx("<w:p/>"), "no-text"), (b"", "unknown-format"),
                 (b'<img src="https://example.invalid/SENTINEL">', "unknown-format")]
        for data, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(self.extract(data, True)["reason"], reason)

    def test_corruption_and_expansion_limits(self):
        for data in (pdf()[:-10], b"%PDF-1.4\nSENTINEL\n%%EOF", b"PK\x03\x04SENTINEL", docx("<")):
            self.extract(data, True)
        self.assertEqual(self.extract(pdf(count=65), True)["reason"], "page-limit")
        huge = pdf(pixels=b"\xff" * 288000, size=1000000)
        self.assertEqual(self.extract(huge, True)["reason"], "raster-limit")
        large = docx("<w:p><w:t>" + "x" * (4 * 1024**2) + "</w:t></w:p>")
        self.assertEqual(self.extract(large, True)["reason"], "xml-limit")

    def test_oversize_file_not_hashed(self):
        with self.source.open("wb") as stream:
            stream.truncate(16 * 1024**2 + 1)
        self.assertEqual(self.invoke("--out", self.out, self.source).returncode, 1)
        self.assertEqual(json.loads(self.out.read_bytes()),
                         {"version": 1, "status": "unsupported", "reason": "input-limit"})

    def test_private_paths_no_links_or_replacement(self):
        self.source.write_bytes(pdf())
        self.out.write_bytes(b"keep")
        self.assertNotEqual(self.invoke("--out", self.out, self.source).returncode, 0)
        self.assertEqual(self.out.read_bytes(), b"keep")
        self.out.unlink()
        alias = self.work / "alias"
        alias.symlink_to(self.source)
        for source in (alias, self.work, "https://example.invalid/private-source"):
            self.assertNotEqual(self.invoke("--out", self.out, source).returncode, 0)
        alias.unlink()
        os.link(self.source, alias)
        self.assertNotEqual(self.invoke("--out", self.out, self.source).returncode, 0)
        alias.unlink()
        self.source.chmod(0o644)
        self.assertNotEqual(self.invoke("--out", self.out, self.source).returncode, 0)
        self.assertFalse(self.out.exists())
