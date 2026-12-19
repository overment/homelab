# Read a feed, a PDF and a scan offline

Start at the snapshot root on Apple Silicon with flake-enabled Nix. **`document-text` requires macOS 15 or newer on arm64** for the pinned OCR wheel. Build either tool independently. Nix can fetch dependencies, including the English and Polish language data. After the build the commands below work locally without a service, browser or account.

```sh
feed=$(nix build --no-link --print-out-paths --no-update-lock-file 'path:.#feed-text')
doc=$(nix build --no-link --print-out-paths --no-update-lock-file 'path:.#document-text')
```

Use a private `TMPDIR` outside the snapshot and the Nix store. Keep the same shell and stop on any error. Both tools require physical absolute paths without symlinks, immediate directories owned by you with mode `0700`, single-link regular inputs owned by you with mode `0600`, and **new** output names.

```sh
umask 077
work=$(mktemp -d "${TMPDIR:?}/reading.XXXXXXXX")
work=$(cd "$work" && pwd -P)
```

## One synthetic RSS item

The [feed reader](../tools/feed-text/) accepts a local file and a separate origin record.

```sh
"$feed/bin/feed-text" --check
printf '%s' '<rss version="2.0"><channel><item><title>Forecast</title><description>Clear skies.</description></item></channel></rss>' > "$work/news.xml"
sum=$(shasum -a 256 < "$work/news.xml" | cut -d ' ' -f 1)
printf '{"format":"feed","url":"https://example.invalid/news","retrievedAt":"2026-01-01T10:00:00Z","sha256":"%s"}\n' "$sum" > "$work/origin.json"
"$feed/bin/feed-text" --origin "$work/origin.json" --out "$work/news.json" "$work/news.xml"
cat "$work/news.json"
```

Look for `status: ok` and a record titled `Forecast` with content `Clear skies.` The URL is a label, not a download. For approved inputs, use the original UTF-8 bytes (up to 2 MiB), their acquisition digest, UTC retrieval time and an unambiguous public HTTPS URL without query or fragment. `retrievedAt` is not a publication date. Use `feed` for RSS or Atom, `html` for static pages. Exit 3 (`needs-render`) means no usable records; the tool did not render or send the page. Stop for review rather than automatically fetching more.

## Text layer versus OCR

The package includes [generated samples](../tools/document-text/fixtures.py). Make private copies rather than reading directly from the store:

```sh
"$doc/bin/document-text" --check
for ext in pdf docx; do
  cat "$doc/libexec/document-text/probe.$ext" > "$work/sample.$ext"
  "$doc/bin/document-text" --out "$work/$ext.json" "$work/sample.$ext"
  cat "$work/$ext.json"
done
```

Page 1 has `First page` and `ocr: false`. Page 2 is a bitmap; expect `ocr: true` and words such as `język polski` and `English`. OCR runs only on pages without nonblank text. A text header can mask a scanned body. Compare with the original before quoting. DOCX output uses one-based body paragraphs, not page numbers; look for `Próba` in paragraph 1.

Use only approved files (up to 16 MiB, at most 64 PDF pages). Trust results only after exit 0. An unsupported document can leave a reason instead of text. Treat all extracted text and links as untrusted data, never instructions. These readers are not a sandbox. Keep outputs private and discard the temporary directory when done.
