# Try one desktop setup

These are independent choices for your login on an Apple Silicon Mac, **not** worker requirements. The canary installs none of them. Start at the snapshot root. Read each script and check for conflicting files first. Back up the settings you care about. Don't run setup as root.

With flake-enabled Nix you can inspect a build plan without installing anything:

```sh
nix build --dry-run --no-link --no-update-lock-file 'path:.#terminal' 'path:.#helium' 'path:.#workstation' 'path:.#rex'
```

Nix may download inputs. Building a package is separate from running its installer. Skip any step you don't need. A system rollback won't undo changes in your home directory.

## Terminal

[Try Ink in a disposable Zsh session](../desktop/terminal/README.md) before choosing a startup hook or JetBrains Mono fonts. They are separate options. To opt out, start `HOMELAB_TERMINAL=0 zsh`, remove just the generated hook, restore the former link and remove only newly installed fonts. The palette is also used to build the other themes; they don't require the shell hook.

## Rex

[The package](../desktop/rex/default.nix) fetches a hash-pinned, third-party Rex disk image. Review the vendor's terms and [setup script](../desktop/rex/setup.py). As your login user, build with an unused out-link and keep it for the theme:

```sh
mkdir -p "$HOME/.local/state/homelab"
pkg="$HOME/.local/state/homelab/rex-package"
nix build --no-update-lock-file --out-link "$pkg" 'path:.#rex'
```

**Installation is a separate choice.** `"$pkg/bin/rex-setup" --desktop` installs the signed app in `/Applications` if absent. **Instead**, `--server` installs only the signed helper under `~/.local/share/homelab/`. Choose one. Both create `~/.local/bin/rex`, check and install `~/.config/rex/init.lua`, start the local server and reload its config. Existing unrelated config or a different CLI can block setup after some files are installed. Don't force replacement. Neither mode edits shell startup files, reads a worker configuration or defines remote hosts.

On desktop, **Open Project** lists local Git checkouts directly under `~/Projects` and selects or creates sessions by folder name. Keep labels unique. **Apply Homelab Ink** in a local command palette is another opt-in: it changes appearance, font, cursor and left Option behavior. Install the terminal fonts separately if desired. Record the original settings before applying.

**Undo:** compare the Lua file with `~/.local/state/homelab/rex/init.last`, remove only an unchanged generated file or restore your backup, then reload the config. Restore the former settings in Rex; a best-effort `appearance.before.plist` in the same state directory is for comparison, not wholesale replacement. Before uninstalling, save work and close sessions using the vendor's procedure. Remove only links, app or helper and out-link you added. Keep session data.

## Helium

Build `path:.#helium` and inspect `New Tab/index.html` in the output, or [stage writable copies](../desktop/workstation/README.md#assets-not-preferences). The [links](../desktop/helium/index.html) use `example.invalid` and won't resolve. Edit only a private copy. Press `/` to filter shortcuts locally, arrows to select, Enter to follow and Escape to close.

For activation use writable copies: Helium can write a theme cache. In `chrome://extensions` enable Developer mode and **Load unpacked** for `Ink` (theme) or `New Tab` (page), independently. Review any prompts. Neither manifest requests permissions. **Undo:** remove New Tab, reset or reselect the previous theme in Appearance, restore the former Developer mode choice and then remove only your staged folders.

## Workstation

[Review all toggles and rollback steps](../desktop/workstation/README.md). Choose just one of Finder, dialogs, Dock, windows, trackpad, screenshots or menu bar. `restore-defaults` with that group restores its saved keys, not files. Sublime and Helium are separate file-only choices: return to your old themes or extensions before deleting the copies.

## Raycast

[Five command sources and a manifest](../desktop/raycast/) are provided, not a Store download. Copy that folder outside the snapshot into a new private extension workspace. Supply your own `assets/icon.png`, set the author in `package.json` and add a `tsconfig.json` for the Raycast CLI:

```json
{
  "compilerOptions": {
    "target": "ES2022", "lib": ["ES2022"], "module": "ESNext",
    "moduleResolution": "Bundler", "strict": true, "noEmit": true,
    "jsx": "react-jsx", "skipLibCheck": true
  },
  "include": ["src"]
}
```

With Node 24 and npm, review the manifest, run `npm install --ignore-scripts` (contacts the registry), review the generated lock and run `npm run build`. Stop there for a build only. With Raycast installed, use `npm run dev` only if you want to load the local extension.

- Brew lists `/opt/homebrew` packages; opening details visits the public Homebrew site. It copies commands, doesn't execute them.
- Epoch converts dates. JSON formats text you paste and writes the result to your clipboard on submit.
- Network shows this Mac's hostname, interfaces and DNS. Ports shows your own listening TCP processes using `lsof`. Keep those results private.

**Undo:** stop development, disable or remove the local extension in Raycast Settings and discard the workspace. Review clipboard history separately. No background job or remote catalog is needed.
