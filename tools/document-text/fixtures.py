"""Synthetic documents for the installed probe and offline tests."""

import io
from pathlib import Path
import sys
import zipfile
import zlib


def docx(body, extra=None, prefix=""):
    data = io.BytesIO()
    document = (prefix + '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                'wordprocessingml/2006/main"><w:body>' + body + '</w:body></w:document>')
    with zipfile.ZipFile(data, "w") as archive:
        def add(name, value):
            # ZipInfo also fixes the timestamp, independent of the build clock.
            archive.writestr(zipfile.ZipInfo(name), value, compress_type=zipfile.ZIP_DEFLATED)

        add("[Content_Types].xml", '''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
          <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
          <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
        </Types>''')
        add("_rels/.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
          <Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
        </Relationships>''')
        add("word/document.xml", document)
        for name, value in (extra or {}).items():
            add(name, value)
    return data.getvalue()


def stream(content, attributes=b""):
    return b"<< /Length %d %s >>\nstream\n%s\nendstream" % (len(content), attributes, content)


def pdf(pixels=None, size=400, action=b"", count=1):
    # Each first page has a real text layer. The optional scan is only a bitmap.
    objects = [b"<< /Type /Catalog /Pages 2 0 R " + action + b" >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               stream(b"BT /F1 14 Tf 10 30 Td (First page) Tj ET")]
    pages = []
    for _ in range(count):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 80] "
                       b"/Resources << /Font << /F1 3 0 R >> >> /Contents 4 0 R >>")
        pages.append(len(objects))
    if pixels is not None:
        objects.append(stream(zlib.compress(pixels), b"/Type /XObject /Subtype /Image /Width 1200 "
                              b"/Height 240 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode"))
        objects.append(stream(b"q 400 0 0 80 0 0 cm /Scan Do Q"))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d 80] "
                       b"/Resources << /XObject << /Scan %d 0 R >> >> /Contents %d 0 R >>"
                       % (size, len(objects) - 1, len(objects)))
        pages.append(len(objects))
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (
        len(pages), b" ".join(b"%d 0 R" % page for page in pages))
    result = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(b"%d 0 obj\n%s\nendobj\n" % (number, obj))
    start = len(result)
    result.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        result.extend(b"%010d 00000 n \n" % offset)
    result.extend(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start))
    return bytes(result)


if __name__ == "__main__":
    # Build inputs only. No font or imaging package is needed at runtime.
    from PIL import Image, ImageDraw, ImageFont

    dest = Path(sys.argv[1])
    image = Image.new("L", (1200, 240), 255)
    font = ImageFont.truetype(sys.argv[2], 54)
    ImageDraw.Draw(image).multiline_text((60, 32), "To jest język polski.\nThis page is in English.",
                                        font=font, fill=0, spacing=24)
    (dest / "probe.pdf").write_bytes(pdf(image.tobytes()))
    (dest / "probe.docx").write_bytes(docx("<w:p><w:r><w:t>Próba</w:t></w:r></w:p>"))
