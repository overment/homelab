# Local codebase scouting in Pi

Delegate read-only repository discovery to any OpenAI-compatible local inference server (Ollama, LM Studio, vLLM, SGLang, llama.cpp, or a local router) while keeping decisions and edits on your primary model.

**Disabled by default.** Existing Pi setups need no changes.

## What the installer manages

`tools/local-scout/pi-local-scout.mjs` configures `~/.pi/agent` by default. Both interactive and non-interactive Pi sessions that load those instructions can delegate to the scout:

- Merges one dedicated provider entry into `models.json` with zero cost fields, leaving existing providers untouched.
- Installs `~/.pi/agent/agents/local-scout.md` with per-agent limits (`read, grep, find, ls` only, no nested delegation, `inheritGlobalContext: false`, `toolBudget`, and `timeoutMs`).
- Installs `~/.pi/agent/local-scout/path-guard.ts` outside `extensions/` and loads it only via `subagentOnlyExtensions`, blocking reads and symlinks that leave the folder where Pi started. To let scouts read other repositories, list their parent folders in `extraFolders`, such as `["~/projects"]`. `extraFolders` rejects hidden path components and the home folder itself. The guard does not hide files inside an allowed folder.
- Adds a marked `<!-- homelab:local-scout -->` delegation block to `~/.pi/agent/AGENTS.md`.
- Removes `toolActivation` from `~/.pi/agent/extensions/subagent/config.json` if the installer previously managed it. Otherwise `--check` flags it for manual removal: `pi-subagents` 0.91 won't load with that setting.

## Setup

1. Install `npm:pi-subagents` 0.91 or later in Pi.
2. Copy [`tools/local-scout/example-config.json`](../tools/local-scout/example-config.json) to `~/.config/homelab/local-scout.json`, set `"enabled": true`, and adjust `baseUrl`, `reasoning` and `thinking` (off in the example, because many local models reject them), `credential` (`$ENV_VAR`, `!command`, or a placeholder for unauthenticated loopback servers), and `model.id`.
3. Compare, apply and verify. Before the first `--apply`, `--check` lists what is missing and exits 1. That is expected:

```sh
node tools/local-scout/pi-local-scout.mjs --check
node tools/local-scout/pi-local-scout.mjs --apply
node tools/local-scout/pi-local-scout.mjs --verify
```

Optional: `extraModels` lists up to 32 additional models for Pi's model picker, with the same fields as `model` except `thinking`. An entry can override `baseUrl`. Scouts always use `model` at the top-level `baseUrl`.

`--check` is local. `--verify` resolves the credential (running `!command` if configured) and checks `/models` at each configured address with the **same credential**. Use only trusted commands and endpoints. This checks model listings, not inference.

## Undo and tests

```sh
node tools/local-scout/pi-local-scout.mjs --remove
node --test tools/local-scout/pi-local-scout.test.mjs
```
