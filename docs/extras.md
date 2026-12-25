# Optional extras and operator checks

The canary doesn't import these modules. Nothing here needs a worker, a collector or a dashboard server to try the fixtures. Start at the snapshot root. Use Node 24, Python 3.13 and a disposable private directory outside the checkout for examples. Keep reports private.

## View a snapshot, not a live system

Serve just the [static files](../extras/status/) on loopback:

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory extras/status
```

Open `http://127.0.0.1:8080/` for the invented active queue. Try `?demo=idle`, `?demo=mixed`, `?demo=long` or `?demo=error`. Expand a machine, filter work or refresh the same fixture. Ticket labels don't navigate to a repository. There is no live data source. Stop the local preview with Ctrl-C.

## Try two synthetic Langfuse dashboards

Inspect [generation.json](../extras/langfuse/generation.json) and [tool.json](../extras/langfuse/tool.json). The [generator](../extras/langfuse/templates.mjs) needs no credentials or trace input. Reproduce one file on stdout with `node extras/langfuse/templates.mjs generation` or substitute `tool`.

These are native dashboard imports targeting the Langfuse 4.97 format. If you have a compatible disposable test project, import a JSON file there. The first counts `GENERATION` observations named `demo.generation` and sums `totalTokens`; the second counts `TOOL` observations named `demo.tool` and shows median `latency`. Expect empty cards until you supply matching synthetic observations. No runs, server, exporter, backups or migration are included. Delete the imported dashboards or discard the test project to undo.

## Choose one host module

For an Apple Silicon Mac with nix-darwin, use a **separate private flake** as in the [worker guide](home-worker.md). You don't need its watch. Add just the desired entry to your own `modules` list. Importing alone leaves each option off. For example:

```nix
homelab.darwinModules.godot-host
{ homelab.godot.enable = true; }
```

- [godot-host](../extras/modules/godot-host.nix) adds `godot` to system packages. It pins the arm64 Godot 4.8 archive and checks the executable digest at build time. Check for an existing conflicting installation first. After an approved installation, compare `godot --headless --version` with `4.8.stable.official.6b1d9928d`.
- [vscreen-host](../extras/modules/vscreen-host.nix) requires an **external, separately reviewed and installed** vscreen binary with `display start` and `display status`. It doesn't build the app or grant permissions. Review the display and capture permissions for the login session before enabling. Set `homelab.vscreen.binary` to the actual absolute executable path (for example `"/Applications/vscreen.app/Contents/MacOS/vscreen"`) and `homelab.vscreen.enable = true;`. This starts a virtual display at login. Check `display status` with the same binary.
- [https-observer](../extras/modules/https-observer.nix) provides `homelab.httpsObserver.enable = true;`. The login agent checks every minute. First put a single approved canonical HTTPS origin such as `https://example.invalid` (replace this non-working example) in `~/.config/https-observer/origin`, outside Nix. Use a private directory (`0700`) and a regular, unlinked, owner-only file (`0600`). No trailing slash, credentials, query or path. The [observer](../extras/https-observer/observer.cjs) requests `/healthz`, without redirects, expecting HTTP 200 and just `{"status":"ok"}` within five seconds. Three misses open an incident; a success closes it. `node extras/https-observer/observer.cjs status` reads local state only. Missing, invalid or three-minute-old data means unknown. This is not a notification service.

Plan with `nix build --dry-run --no-link 'path:.#darwinConfigurations.trial-mac.system'` from your private flake (substitute your configuration). Build without `--dry-run` and review the result before any activation. A switch may restart services. Only the operator should apply changes, never to the supplied canary. To reverse, set the relevant option to `false` or remove both the import and settings, rebuild and have the operator restore the reviewed configuration. Verify the login agent is gone before removing any external app, origin file or `~/.local/share/https-observer` state. Revoke unneeded permissions separately.

## Run an individual check

```sh
scratch=$(mktemp -d "$HOME/checks.XXXXXXXX")
cp worker/hosts/canary.limen.json "$scratch/a.fixture.json"
cp worker/hosts/canary.limen.json "$scratch/b.fixture.json"
node checks/scripts/limen/limen-copy-check.mjs "$scratch/a.fixture.json" "$scratch/b.fixture.json"
checks/capability-check --json
```

- The copy check accepts separate `.fixture.json` files for the same machine and reports changed categories, not values. Exit 0 means equal bytes, 1 means different and 2 means unknown. Don't point it at live settings.
- `capability-check` inspects tools on PATH and local speech model inventory. Help or version output doesn't prove a job works. `--verify-model nano` also hashes files at the standard per-user location. `--firecrawl-readiness` explicitly contacts loopback port 3002.
- Choose an approved package directory with `LAB_TOOL_ROOT=$(nix build --no-link --print-out-paths 'path:.#media-tools')` then `export LAB_TOOL_ROOT` and `checks/lab-tool ffprobe -version`. It runs a known CLI in that directory, not an arbitrary PATH fallback. Unset the variable afterwards.
- `node checks/limen-attention.mjs example-org/worker-trial your-reviewer-app` is **online**. Substitute only an authorized repository and the login of your own reviewer App, without `[bot]`. With another login, `reviewer` stays `null` even after a review. Use a separately authenticated read-only `gh`. It reports held issues, run pull requests and recent wake failures. Incomplete results aren't proof of a quiet queue.
- [workspace_report.py](../checks/workspace_report.py) compares a requirements document on stdin with a trusted operator file. It never installs dependencies, opens declared inputs or proves a project builds. This no-grants example should report unavailable for both roles and exit 1:

```sh
printf '%s\n' '{"scope":{},"mode":"no-install","roles":{}}' > "$scratch/operator.json"
python3 -B checks/workspace_report.py "$scratch/operator.json" <<'JSON'
{"schema":1,"capabilities":[{"name":"compile","required":true,"inputs":["demo.txt"]}]}
JSON
```

## Store safety

**Inspect before building.** Nix may copy the whole source directory to a readable store before any check runs. Never put plaintext credentials inside. [source.nix](../checks/source.nix) runs formatting, lint and common key-pattern checks on this public tree as part of `nix flake check --no-update-lock-file path:.`. [modules.nix](../checks/modules.nix) evaluates independent on/off examples and runs offline observer and fixture tests.

For a separate post-build check, use a built system output, `nix-store`, Bash and Python. Start with a synthetic marker outside the flake:

```sh
printf '%s\n' 'DEMO=synthetic-pear-marker' > "$scratch/marker.env"
system=$(nix build --no-link --print-out-paths 'path:.#darwinConfigurations.canary.system')
checks/secrets-absent-from-store.sh --system "$system" "$scratch/marker.env"
```

This can read a large closure. It uses only explicitly supplied files, looking for simple environment values of at least 12 bytes or PEM body lines of at least 40 bytes. It scans regular files, not symlinks, with additional key patterns in the system output. No match isn't proof of absence: encodings, archives, short or split values and other store paths can escape detection. On a match stop; investigate privately before any deployment. Discard the scratch directory when done. A rollback doesn't erase old store contents.
