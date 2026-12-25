# One home worker, one task

Target: one spare Apple Silicon Mac, one slot and one disposable private GitHub repository. The operator's laptop can go offline. The Mac cannot. A real job sends code and prompts to the configured provider and can cost money. Use only a project you control with synthetic content and a spending limit.

## 1. Preview without access

Run the [preview commands](../README.md#safe-preview), read the [example host](../worker/hosts/canary.nix) and [assertions](../worker/tests/worker.nix), then inspect the planned agent:

```sh
nix eval --json --no-update-lock-file 'path:.#darwinConfigurations.canary.config.launchd.user.agents."limen.watch".serviceConfig.ProgramArguments'
```

Expect the system Node, a placeholder entry point and `watch`. No installation or registration takes place. If you only have Nix, stop here. To continue, obtain a compatible Limen release with its setup instructions, a supported Pi engine and model account, and GitHub permission to install separate builder and reviewer Apps. This is a host recipe, not a way to acquire those dependencies. Do not substitute an unverified download.

## 2. Prepare a private configuration

Use a dedicated, non-shared login on a backed-up, disk-encrypted Mac. Keep the screen locked when away. Provide mains power, network, free disk space and a sleep policy suitable for long jobs. Do not expose a network listener. A login agent needs a logged-in session, not an open terminal. Sleep interrupts work; logout ends the session. After reboot, unlock, log in and verify the worker again.

Create a separate private directory. Put a clean copy of this snapshot in `kit/` there, with no Git metadata. Keep it intact for regression checks. Alongside it, start a private `flake.nix`:

```nix
{
  inputs.homelab.url = "path:./kit";
  inputs.nix-darwin.follows = "homelab/nix-darwin";
  outputs = { homelab, nix-darwin, ... }: {
    darwinConfigurations.trial-mac = nix-darwin.lib.darwinSystem {
      modules = [
        homelab.darwinModules.common
        homelab.darwinModules.limen-host
        ./host.nix
      ];
    };
  };
}
```

Add `host.nix` alongside the flake (replace the examples). Run `nix flake lock path:.` once in this directory and review the lock before building.

```nix
{ config, ... }:
{
  homelab = {
    user = "operator";
    nixInstaller = "determinate";
    limen = {
      entrypoint = "bin/worker.ts";
      runsFolder = "${config.homelab.home}/worker-runs";
      path = [
        "/run/current-system/sw/bin"
        "${config.homelab.home}/.local/bin"
        "/usr/bin" "/bin" "/usr/sbin" "/sbin"
      ];
    };
  };
}
```

- Use your existing login and actual installer (`upstream` if nix-darwin manages Nix). Review `system.stateVersion = 7` against your system. Start on a fresh machine; don't overwrite an existing setup. The module does not manage shell startup files by default.
- Install Limen separately under `~/.local/share/limen/app`. Set `entrypoint` to the **actual** relative Node CLI file from that release, not a shell wrapper. Confirm it supports Node 24 and the `watch` subcommand. Install and authenticate Pi as that login, adding its binary directory to `path` if needed. No login shell is read by the agent. Do not also install a second watch service.
- Create the runs directory on local encrypted storage with mode `0700`. Use an APFS volume: current Limen releases then let many runs share the disk space of one copy of the Git history. Use an absolute path in the live settings. The example volume is not created by this flake. Verify the release supports your chosen location and sandbox before starting.
- Leave `configuration` unset to keep live settings out of the store. Only point it at a non-sensitive fixture if you want a byte comparison. Optional `darwinModules.secrets` expects encrypted age files and a provisioned host identity; it isn't needed for this trial.

## 3. Limit access before starting

1. Initialize a private scratch project with an initial commit, issues enabled and an `AGENTS.md` that says: “Only edit `trial.txt`. Run `grep -Fx worker-ok trial.txt`. Request review; leave merging to the owner.”
2. Follow your Limen release's App setup. Install both Apps **only** on this project, with the respective permissions required by that release. Store `apps.json`, `config.json` and the two separate `keys/*.key` files under `~/.config/limen` outside source control (directories `0700`, files `0600`). Keep provider credentials out of jobs, plists and Nix. Do not grant the worker a whole login home.
3. Use Limen's `repo add` workflow for your `owner/repo`. Review the proposed files and labels. Before assigning work, ensure the default branch contains `.github/limen.json` with `{"review":"always","merge":"owner"}`. Confirm both Apps can access it. Do not enable automatic merging.
4. Check the live settings against [the fixture](../worker/hosts/canary.limen.json). Set your sole repository, unique machine and matching place (e.g. `trial-mac`), absolute runs directory, supported provider/model and `limits.mostRunsAtOneTime` of `1`. Keep sandboxing on. Nix tools need `/nix/store` readable, which exposes **the entire store** to jobs. If it contains sensitive material or that grant isn't acceptable, stop. Don't copy the placeholder model, add secrets to the settings or give jobs access to App keys.
5. Run the installed CLI's `doctor` and `doctor --engine` in the login session. Resolve any access, sandbox or engine failure before activation. A host binary on the watch PATH may still be invisible in a job.

## 4. Build, inspect, then decide

In your private flake, assuming you named the configuration `trial-mac`:

```sh
nix build --no-update-lock-file 'path:.#darwinConfigurations.trial-mac.system'
```

Review the resulting activation script, user LaunchAgent, paths, folder permissions and rollback plan against the existing system. A switch can replace files and start or restart services. Only the operator should activate a reviewed generation, using the normal nix-darwin switch procedure for that private configuration, with no pending work. **Never switch the stock example.** After login run `/run/current-system/sw/bin/homelab-check`. Inspect `~/.local/share/limen/watch.log` privately for successful polls of the intended repository. No poll means no trial.

## 5. Exercise the handoff

Open an issue asking: “Write `worker-ok` as the only line of `trial.txt`. Run the project check and report the command and result. Return ready for independent review, not a review bypass.” Add only `run:trial-mac` (substitute your place). Close the laptop once the assignment is visible. Check through GitHub later:

- The intended worker claimed the issue. The builder opened a PR containing only the expected change and reported the check.
- A separate reviewer checked **that head commit**, including the same command in a fresh workspace. With one slot the roles run sequentially. A skipped review is not a pass.
- The PR remained unmerged. Verify the diff and check independently before deciding to merge or close it.

If nothing happens, check the label, repository selection, session, sleep, free space, polling and App access. If a run stalls, inspect its last handoff before retrying; don't delete locks or post duplicate requests. A green service check alone is not success.

To retire or roll back, first prevent new claims using the installed release's drain procedure. Wait for runs and pending handoffs to finish, preserve any unpublished work and back up private settings. Remove the registration and restore the previous reviewed system generation or remove the agent through your private configuration. Verify polling has stopped, revoke the trial grants and retire the project. A system rollback does not restore application files, credentials or GitHub changes.
