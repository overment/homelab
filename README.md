![Homelab](docs/homelab-cover.jpg)

# Homelab

**Prepare an Apple Silicon Mac for unattended coding work, or borrow standalone CLI tools, checks and desktop setups.**

I run unattended coding jobs on Macs at home and use a small set of local tools when I'm at the keyboard. Homelab is the machine-setup side of that workflow: `nix-darwin` modules for a worker host, offline media and document tools, optional AI clients, desktop setups and standalone checks.

> **This snapshot is my own setup, not an installer.** It ships **one fictitious Apple Silicon Mac named `canary`** as a reference. Never activate `canary` as-is. Read the code, preview it safely, adapt the modules in a private flake, or borrow individual packages.

[Safe preview](#safe-preview) · [Run one home worker](docs/home-worker.md) · [Design goals](VISION.md)

## What runs where

Homelab is the companion repository to [Limen](https://github.com/overment/limen). Limen is the GitHub-driven coding harness that claims issues, runs sandboxed builder and reviewer sessions, and opens pull requests. Homelab prepares the Mac underneath it and provides standalone tools you can also use without a worker. Neither project requires the other.

1. **On GitHub**, an issue describes the outcome, how to check it and what to leave alone. Limen delivers a pull request for you to inspect.
2. **On the worker Mac**, `nix-darwin` declares base tools, folder permissions, optional encrypted files, a `launchd` login agent (`limen.watch`) and `homelab-check`. A separately installed Limen polls approved repositories and runs builder and reviewer sessions in isolated workspaces.
3. **On your interactive Mac**, the desktop setups, offline readers, media tools and operator checks run on demand. None of them needs a worker, Limen or a background service.

## Safe preview

**[Start with one spare Mac and a disposable private repository →](docs/home-worker.md)**

On Apple Silicon macOS with Nix flakes and `nix-command` enabled, **evaluate and plan first — don't switch**. Nix may download locked inputs and use its store and caches, but neither command below activates a host, edits your desktop or needs worker accounts:

```sh
nix flake check --all-systems --no-build --no-update-lock-file path:.
nix build --dry-run --no-link --no-update-lock-file 'path:.#darwinConfigurations.canary.system'
```

The first command evaluates the checks and packages; the second plans a system build for `canary`. A full `nix flake check --no-update-lock-file path:.` builds the example and runs the test suite, including offline client tests and synthetic retrieval (macOS 15+ for OCR). It does not download model weights or query paid services.

### Adapting pieces with your coding agent

Your coding agent can inspect [flake.nix](flake.nix), run read-only checks and draft your private configuration. Here's how to keep the boundary clean:

1. **Keep this snapshot untouched** in a separate private directory so you can compare against it later.
2. **Compose a private flake** importing only the modules you need: `darwinModules.common` (Git, `gh`, ripgrep, Node 24, folder modes and checks), `darwinModules.limen-host` (`limen.watch`, explicit `PATH`, logs and host checks; does not install Limen) and optional `darwinModules.secrets` (`agenix` wrapper for `0600` files; `canary` declares none). Replace `canary` with your own host file.
3. **Supply live access privately.** A real worker trial needs a dedicated login, a separately installed [Limen](https://github.com/overment/limen), Pi with model access, separate builder and reviewer GitHub Apps and a disposable private repository. Never put plaintext credentials inside a flake source directory: other users and jobs may read the Nix store.
4. **Build, inspect, then switch yourself.** A green build doesn't prove credentials, sandbox visibility or polling work. Review the built system and let only the operator activate a reviewed generation with no pending work.

## Cherry-pick standalone tools

You don't need `nix-darwin` or a worker to borrow packages, scripts or desktop setups. Build a single package directly from the snapshot root — for example:

```sh
nix build --no-link --print-out-paths 'path:.#video-frames'
```

- **Media & offline reading** ([tools/](tools/)) — `media-tools` (FFmpeg, FFprobe, yt-dlp, Deno and EJS), `video-frames` (timestamped PNG sampler), `feed-text` (RSS, Atom and static HTML) and `document-text` (PDF/DOCX with local English/Polish OCR on macOS 15+).
- **Local AI & opt-in clients** ([tools/](tools/)) — offline MLX transcription (`transcribe-local`), local embeddings, caption-first `video_brief.py` and `hf-fetch`, plus separate clients for Gemini (`transcribe`), Brave (`brave-search`) and your own Firecrawl (`firecrawl-local`). No weights or servers included.
- **Desktop setups** ([desktop/](desktop/)) — Ink Zsh and fonts, Rex, Helium theme and new tab, individual macOS preferences, Sublime assets and five Raycast command sources. None is part of `canary`.
- **Checks & opt-in extras** ([checks/](checks/), [extras/](extras/)) — file, store and media checks, WebKit/Godot/Rust/pnpm probes, operator reporters, a read-only Pi briefing guard, three opt-in host modules (`godot-host`, `vscreen-host`, `https-observer`), a static status viewer and synthetic Langfuse dashboard imports.

## What stays private

This [one-way export](docs/public-boundary.md) leaves out my real machines, host settings, projects, bookmarks, credentials, deployment scripts, live collectors, model serving, search infrastructure, dashboards, operational records and repository history. Keep yours separate in your own private setup too.

## Explore

| I want to… | Read |
| :--- | :--- |
| Preview the system or run a first task | [Safe preview](#safe-preview) · [One home worker, one task](docs/home-worker.md) |
| Sample a clip without uploading it | [Media inspection](docs/media-inspection.md) |
| Read a feed, PDF or DOCX offline | [Offline reading](docs/offline-reading.md) |
| Transcribe, compare searches or prepare a model | [Speech, search and local AI](docs/local-ai.md) |
| Delegate read-only Pi discovery to a local model | [Local codebase scouting](docs/local-scout.md) |
| Try or undo one desktop setup | [Desktop setup](docs/desktop-setup.md) |
| Enable an extra module, view synthetic status or check store safety | [Extras and operator checks](docs/extras.md) |
| Verify files, probe an isolated job or inspect a review | [Utilities](docs/utilities.md) |
| Understand what travels and why | [Public boundary](docs/public-boundary.md) · [Design goals](VISION.md) · [MIT license](LICENSE) |

## About this project

I maintain this setup privately and publish selected snapshots to [Homelab](https://github.com/overment/homelab). [Bug reports with a minimal reproduction](CONTRIBUTING.md) are welcome. I don't accept outside pull requests. Please [report security issues privately](SECURITY.md).
