"""One in-memory job. No paths, links, actions or commands from the document."""

import io
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile


MAX_XML = 4 * 1024**2
MAX_TEXT = 1_000_000
SCALE = 3  # 216 dpi at the usual 72 units/inch


class Unsupported(Exception):
    """Fixed reason codes only."""


def require(condition, reason):
    if not condition:
        raise Unsupported(reason)


def recognize(page):
    import tesserocr as tess

    width, height = (math.ceil(n * SCALE) for n in page.get_size())
    require(0 < width <= 8192 and 0 < height <= 8192 and width * height <= 12_000_000,
            "raster-limit")
    bitmap = page.render(scale=SCALE, grayscale=True, draw_annots=False, may_draw_forms=False,
                         limit_image_cache=True)
    pixels, stride = bytes(bitmap.buffer), bitmap.stride
    bitmap.close()
    # Fresh recognizer per page: no adaptive state from earlier pages.
    with tess.PyTessBaseAPI(path=str(Path(__file__).parent / "tessdata"), lang="pol+eng",
                            oem=tess.OEM.LSTM_ONLY, psm=tess.PSM.AUTO) as api:
        require(set(api.GetLoadedLanguages()) == {"pol", "eng"}, "ocr-unavailable")
        api.SetImageBytes(pixels, width, height, 1, stride)
        api.SetSourceResolution(216)
        return api.GetUTF8Text().strip()


def pdf(data):
    import pypdfium2 as pdfium

    require(data.rstrip().endswith(b"%%EOF"), "invalid-pdf")
    pages = []
    remaining = MAX_TEXT
    # No form environment, JavaScript, actions, attachments or link handling.
    with pdfium.PdfDocument(data) as document:
        require(pdfium.raw.FPDF_DocumentHasValidCrossReferenceTable(document), "invalid-pdf")
        require(pdfium.raw.FPDF_GetSecurityHandlerRevision(document) == -1, "encrypted-pdf")
        require(0 < len(document) <= 64, "page-limit")
        for number, page in enumerate(document, 1):
            layer = page.get_textpage()
            require(layer.count_chars() <= remaining, "text-limit")
            text = layer.get_text_bounded(errors="strict").strip().replace("\r\n", "\n")
            layer.close()
            ocr = not text
            if ocr:
                text = recognize(page)
            page.close()
            remaining -= len(text)
            require(remaining >= 0, "text-limit")
            pages.append({"page": number, "ocr": ocr, "text": text})
    require(any(p["text"] for p in pages), "no-text")
    return {"format": "pdf", "pages": pages}


class NoDoctype(ET.TreeBuilder):
    def doctype(self, *args):
        raise Unsupported("xml-doctype")


def docx(data):
    # Read exactly one part, never unpack the archive or resolve relationships.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        require(len(names) <= 1024, "archive-limit")
        require("[Content_Types].xml" in names and names.count("word/document.xml") == 1,
                "not-docx")
        require(not any(n.lower().endswith("vbaproject.bin") for n in names), "macros")
        part = archive.getinfo("word/document.xml")
        require(part.file_size <= MAX_XML, "xml-limit")
        require(part.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), "compression")
        root = ET.fromstring(archive.read(part), parser=ET.XMLParser(target=NoDoctype()))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = root.find(w + "body")
    require(root.tag == w + "document" and body is not None, "not-docx")
    whitespace = {w + "tab": "\t", w + "br": "\n", w + "cr": "\n"}
    paragraphs = []
    remaining = MAX_TEXT
    for number, paragraph in enumerate(body.iter(w + "p"), 1):
        require(number <= 10000, "paragraph-limit")
        runs = []
        for node in paragraph.iter():
            require(node is paragraph or node.tag != w + "p", "nested-paragraph")
            if node.tag == w + "t":
                runs.append(node.text or "")
            elif node.tag in whitespace:
                runs.append(whitespace[node.tag])
        text = "".join(runs).strip()
        remaining -= len(text)
        require(remaining >= 0, "text-limit")
        if text:
            paragraphs.append({"paragraph": number, "text": text})
    require(paragraphs, "no-text")
    return {"format": "docx", "ocr": False, "paragraphs": paragraphs}


def extract(data):
    if data.startswith(b"%PDF-"):
        return pdf(data)
    if data.startswith(b"PK\x03\x04"):
        return docx(data)
    raise Unsupported("unknown-format")


if __name__ == "__main__":
    try:
        result = {"status": "ok", **extract(sys.stdin.buffer.read())}
    except Unsupported as error:
        result = {"status": "unsupported", "reason": str(error)}
    except Exception:
        # Never return a native diagnostic, document fragment or partial result.
        result = {"status": "unsupported", "reason": "invalid-or-unreadable"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode())
