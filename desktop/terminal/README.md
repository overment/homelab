# Ink for interactive Zsh

From the snapshot root, build a package with a stable out-link. Use a new path and keep it while you use the shell; the link protects the package from garbage collection.

```sh
mkdir -p "$HOME/.local/state/homelab"
pkg="$HOME/.local/state/homelab/terminal-package"
nix build --no-update-lock-file --out-link "$pkg" 'path:.#terminal'
```

**Try one shell first.** Start `zsh -f` and source `~/.local/state/homelab/terminal-package/init.zsh` there. Exit to discard the shell changes. Zsh and tools can still write history, caches and completion files. The package prepends its tools to interactive `PATH`, sets history sharing, a Starship prompt, Git shortcuts and Delta paging. Try `ll`, `lt`, `lg`, `z`, Ctrl-R for history and Ctrl-T for files. Noninteractive shells skip the hook.

Choose only the steps you want, as the login user, after reviewing [activate](activate):

- `"$pkg/activate" --files-only` creates or repoints `~/.config/homelab/terminal`. No startup file or font changes. Check for an existing link first; a hook that already uses it will see the new version.
- `"$pkg/activate" --hook` sets the same link and appends one source line to `${ZDOTDIR:-$HOME}/.zshrc` for **all interactive Zsh sessions**. It creates a missing file, backs up an existing regular file under `~/.config/homelab/` before appending, and won't edit a symlink. Start a new shell to check.
- `"$pkg/activate" --fonts` copies four JetBrains Mono faces to `~/Library/Fonts`, skipping existing names. Record which files were new. The [Rex setup](../../docs/desktop-setup.md#rex) is separate.

**Undo:** use `HOMELAB_TERMINAL=0 zsh` to skip this hook, or `zsh -f` for recovery. Remove just the added source line after comparing the backup. Restore the earlier terminal link or remove the link if new. Remove only unchanged fonts you added. Open a fresh shell before retiring the package out-link. Don't replace later startup edits or delete history.
