# Run one check at a time

These files run directly, not as services. Start at the snapshot root with Python 3.13 or Node 24 as appropriate. Use trusted tools and a disposable, unprivileged workspace without credentials. Use a private `TMPDIR` outside the snapshot, stop on errors and keep reports private. The review query needs separate authorized GitHub access. A successful check only describes the environment where you ran it. Use the `checks/` paths below even if a usage message from a shared script shows a different directory.

## Check a media snapshot

[`media_artifacts.py`](../checks/media_artifacts.py) checks file inventory, hashes, recipes and expiry without deleting anything. It needs its **own** version 1 manifest, not the output of `video-frames`. Try this one-source example outside the repository:

```sh
umask 077
base=$(mktemp -d "${TMPDIR:?}/artifacts.XXXXXXXX")
base=$(cd "$base" && pwd -P)
python3 -B - "$base" <<'PY'
import hashlib, json, pathlib, sys
sys.path.insert(0, 'checks')
from media_artifacts import replay_key
scope = {'project': 'demo', 'purpose': 'sample'}
root = pathlib.Path(sys.argv[1]) / 'demo' / 'sample'
for folder in ('raw', 'derived', 'evaluations', 'cache'):
    (root / folder).mkdir(parents=True)
data = b'hello'
(root / 'raw' / 'note').write_bytes(data)
item = {'id': 'note', 'kind': 'source', 'source': 'local:note', 'parents': [],
        'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
        'createdAt': '2020-01-01T00:00:00Z', 'expiresAt': '2099-01-01T00:00:00Z',
        'producer': {'tool': 'demo', 'revision': 'a' * 40, 'model': None,
                     'settings': {'profile': 'example'}}}
item['key'] = replay_key(scope, item, {})
(root / 'manifest.json').write_text(json.dumps({'version': 1, 'scope': scope, 'artifacts': [item]}))
PY
python3 -IB checks/media_artifacts.py check "$base" demo sample
python3 -IB checks/media_artifacts.py preview "$base" demo sample
```

Expect one artifact and zero cache bytes. Keep directories `0700`, files `0600`, and use no links. Discard the example after checking it. For `reuse BASE PROJECT PURPOSE ID KEY`, compute the expected replay key independently from the requested recipe and approved inputs.

## Verify local files

[`hf-verify`](../checks/hf-verify) reads `.hf-manifest.tsv` in a directory you trust. Each line is a byte count, SHA-256 (or `-` for size only), and relative path, separated by tabs. It downloads nothing. For example:

```sh
work=$(mktemp -d "${TMPDIR:?}/verify.XXXXXXXX")
printf abc > "$work/sample"
printf '3\tba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\tsample\n' > "$work/.hf-manifest.tsv"
./checks/hf-verify "$work"
```

Expect `OK 1 files`. Remove this temporary directory after the check. For real data verify the manifest independently. Success does not authenticate it or rule out extra files.

## Probe an isolated job

Use a fresh job with outbound traffic denied, a private temporary directory and independently verified read-only inputs. These probes execute supplied software. Set the variables below to your approved absolute paths and exact version or digest pins. If an input is missing, stop; don't download a fallback or expand access.

- **[WebKit](../checks/webkit-check.cjs)** — `node checks/webkit-check.cjs builder "$driver" "$browsers" "$driverVersion" "$engineVersion"`. Supply the `playwright-core` package directory, browser cache directory and two numeric versions. The driver launches headless WebKit to compute `42` in a synthetic page. Look for `verified` and `synthetic-dom`. Run separately with `reviewer` in that environment; the label does not create isolation.
- **[Godot](../checks/godot_check.py)** — `python3 -IB checks/godot_check.py --engine "$engine" --sha256 "$digest" --version "$version"`. Use the actual Godot 4 executable, not a link, its lowercase SHA-256 and full version string. Checks a generated headless project. Leave `--display` and `--capture` off unless explicitly approved.
- **[Rust](../checks/rust_job_probe.py)** — set `probe="$PWD/checks/rust_job_probe.py"`, then move to an empty scratch directory outside Git and any Cargo workspace. `python3 -IB "$probe"` should report `blocked (missing-input)` for a fresh home. In another empty directory, `python3 -IB "$probe" --approved-read-only-root "$root"` checks a trusted rustup layout with Rust and Cargo 1.92.0 for Apple Silicon. It checks a dependency-free library offline, not your project.
- **[pnpm](../checks/pnpm-readiness.mjs)** — only in a network-denied Limen macOS `sandbox-exec` job, run `node checks/pnpm-readiness.mjs "$package"` with the unpacked pnpm 10.11.0 package directory in the Nix store, not a shim. Don't simulate the job marker. `tool=ready` means the version and listing of a generated project passed, not that dependencies can be installed.

## Observe a review

[`node checks/review-status.mjs owner/name 42`](../checks/review-status.mjs) **contacts GitHub** through an already authenticated `gh`. Substitute a repository and pull request you may read. It queries review requests and opinions on the current head; it does not request reviews or post comments. Missing evidence is unknown. A pending request does not mean someone is working on it.

## Test the briefing guard

`node --test checks/briefing/briefing-guard.test.mjs` runs offline with a fake Pi API. For optional interactive use, read the [isolated launch instructions and limits](../checks/briefing/README.md) first. Use a separate process with only a reviewed, redacted `briefing.json`. Don't install the guard globally. It restricts tool calls, not the operating system or provider; prompts and report contents can reach a model.
