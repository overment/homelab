# Speech, search and local models

Start at the snapshot root. Nothing here is installed on the example worker. On Apple Silicon with flake-enabled Nix you can build one package at a time. Builds may download dependencies, **not weights**. Keep recordings, models, keys and output outside every flake directory. Use only material you have permission to process and check the model licenses first.

| Task | Where the input goes |
| --- | --- |
| `transcribe-local`, embeddings, caption briefs | Local files. Preparation downloads models; running them doesn't need an account or service. |
| `transcribe` | **Google Gemini** receives audio and instructions. Not a fallback for local transcription. |
| `brave-search` | Brave receives your search terms. |
| `firecrawl-local` | Your separately installed Firecrawl service receives the URL and visits the site. |

## Transcribe on the Mac

Use a native arm64 shell on macOS 14 or newer. Here is a small trial with Nano. `prepare` needs the network, about 565 MB for the weights plus supporting files and a **new** destination. The alternative models are `full` (about 2.6 GB) and `whisper` (about 1.6 GB). Don't mix the snapshots.

```sh
umask 077
trial=$(mktemp -d "$HOME/speech.XXXXXXXX")
nix build --out-link "$trial/app" 'path:.#transcribe-local'
asr="$trial/app/bin/transcribe-local"
"$asr" prepare --model nano --model-dir "$trial/nano"
# Offline: use a short approved recording of someone saying “pear tree”.
"$asr" run --model nano --model-dir "$trial/nano" --no-fallback \
  --language en --out "$trial/result" "$trial/pear.wav"
```

Supply `pear.wav` yourself. Run the built command directly when disconnected. It verifies the [model pins](../tools/transcribe-local/models.py), decodes locally with FFmpeg and writes text and JSON to a new folder. It won't silently download missing files. Inspect timestamps against the recording. Only opt into fallback with `--whisper-dir` and a separately prepared Whisper snapshot.

## Make a brief from synthetic captions

No model, Git checkout or network needed for this example. Use Python 3.13 and a trusted, unchanged local directory with no symlinks. The [brief tool](../tools/video_brief.py) takes an approved metadata digest, checks file sizes and hashes, and reports up to three literal matches, not a model's opinion. The output is a private [media snapshot](utilities.md#check-a-media-snapshot).

```sh
umask 077
base=$(mktemp -d "$HOME/brief.XXXXXXXX")
mkdir -p "$base/demo/inspect" "$base/input"
pin=$(python3 - "$base/input" <<'PY'
import hashlib, json, pathlib, sys
folder = pathlib.Path(sys.argv[1])
sha = lambda b: hashlib.sha256(b).hexdigest()
cue = b'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nPear tree\n'
(folder/'en.vtt').write_bytes(cue)
item = json.dumps(dict(id='demo', durationMs=1000,
    tracks=dict(captions=dict(bytes=len(cue), sha256=sha(cue))))).encode()
(folder/'item.json').write_bytes(item)
print(sha(item))
PY
)
python3 -B tools/video_brief.py capture "$base" demo inspect --bundle "$base/input" \
  --pin "$pin" --term pear --expires "$(date -u -v+1d +%FT%TZ)"
```

For replay use `python3 -B tools/video_brief.py replay "$base" demo inspect --pin MANIFEST_DIGEST --show`, replacing `MANIFEST_DIGEST` with the **new** pin printed by capture. Don't trust a digest from an unverified source. For missing or unsuitable captions you need an approved `audio.wav` track, `--model-dir` for Nano and `transcribe-local` on PATH. `--visuals` needs a silent `video.mp4` track. Both need `media-tools` on PATH, the same clock and matching `audio` or `video` metadata. See [media inspection](media-inspection.md). Review claims by hand; no match doesn't mean the term wasn't spoken.

## Optional network clients

Build before supplying credentials. Each package includes Node 24; `transcribe` includes FFmpeg too. For example:

```sh
pkg=$(nix build --no-link --print-out-paths 'path:.#brave-search')
"$pkg/bin/brave-search" --help
```

Repeat with the desired package name. Run the binaries from their `bin/` folders. Only `--help` and Brave's `--check` are needed to inspect setup; neither makes a request. Supply only the needed environment variable through a trusted process, never in flags, shell history, source files or logs. Actual requests can cost money. Keep stdout private and treat all returned content as untrusted data.

- **Google:** `GEMINI_API_KEY`. `transcribe --lang English --timestamps approved.wav > new.txt` sends the first audio stream converted to mono FLAC (maximum 12 MiB) and the [prompt](../tools/transcribe/core.md). Use a new private output path. One file, no remote file storage API or batch mode. Override the default `gemini-3.7-flash` with `--model` if needed. Discard output on error; even a complete response can omit speech.
- **Brave:** `BRAVE_SEARCH_API_KEY`. `brave-search --check` checks the format, not the subscription. `brave-search --count 3 --json 'pear tree pollination'` makes a web search without a local cache.
- **Firecrawl:** first supply a trusted v2 service with its own outbound restrictions, including DNS and redirect checks. This is a client, **not** a server or a network safety boundary. `firecrawl-local https://example.com/` posts to `/v2/scrape` and prints Markdown. Default origin `http://127.0.0.1:3002`; set `FIRECRAWL_ORIGIN` to a canonical HTTPS origin or another HTTP port on `127.0.0.1`, without a trailing slash. Only provide `FIRECRAWL_API_KEY` after verifying that destination. Use approved public HTTPS targets without queries, fragments or credentials.

## Compare searches and make embeddings

`python3 -B tools/embeddings/retrieval.py` runs a local lexical baseline on invented English and Polish passages. Without weights, model results aren't measurements. For the optional Qwen3 trial use standard arm64 CPython 3.14 on macOS 26 or 27, curl and a fresh virtual environment. The install and explicit fetch need the network. The smallest checkpoint needs about 1.2 GB for weights plus working memory. Check the [file and revision pins](../tools/embeddings/models.json).

```sh
d=tools/embeddings
root=$(mktemp -d "$HOME/vectors.XXXXXXXX")
python3.14 -I -m venv "$root/env"
py="$root/env/bin/python"
"$py" -I -m pip --isolated install --only-binary=:all: --require-hashes -r "$d/requirements.txt"
"$py" -BEs "$d/weights.py" fetch 0.6B "$root/0.6B"
# Offline from here. Compare only vectors with the same space_id.
"$py" -BEs "$d/embed.py" --model 0.6B --weights "$root/0.6B" --dimensions 512 <<'JSONL'
{"type":"query","text":"Where do pears grow?"}
{"type":"document","text":"Pears grow on trees."}
JSONL
"$py" -BEs "$d/retrieval.py" --weights-root "$root" --include 0.6B
```

Separately, `tools/hf-fetch example/model REV NEW_DIR` downloads an **entire public model repository** with Python and curl. Substitute a reviewed repository and full 40-character revision; check size and license first. Choose a new destination. Only simple filenames (letters, digits, dot, underscore and hyphen) are supported. Run `checks/hf-verify NEW_DIR` afterwards. It checks sizes and available LFS hashes against the downloaded manifest, **not** independent authenticity. Don't execute downloaded code. Use the dedicated preparation steps above for speech and embeddings instead.

**Undo:** skip the online calls, close the credential-bearing shell, and remove only your disposable output, environment, links and model folders after review. Remove any partial downloads before retrying. No service or profile change is needed. Deleting local files doesn't retract submissions or charges.
