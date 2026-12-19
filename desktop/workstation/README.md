# Workstation: one choice at a time

Nothing runs on build, login or a system switch. As the graphical login user on macOS, review [the keys and destinations](apply.py) and back up your settings first. From the snapshot root, list the choices or explicitly name **one** group. There is no apply-all mode.

```sh
nix run 'path:.#workstation' -- --help
```

For example, to opt into the Dock settings only, run `nix run 'path:.#workstation' -- apply dock`. To undo that group, review the backup and run `nix run 'path:.#workstation' -- restore-defaults dock`. Substitute the same group name in both commands:

| Group | Changes on apply | What rollback covers |
| --- | --- | --- |
| `dialogs` | Expand Save and Print dialogs | Previous expansion keys |
| `finder` | Extensions on, hidden files off, list view, folders first, path and status bars, search current folder, avoid network metadata files | Those Finder, global and network preferences; not existing metadata |
| `dock` | Auto-hide and timing, size 40, no magnification or recent apps, no recent-use reorder of Spaces | Dock and Spaces preferences, not pinned apps |
| `windows` | Hide desktop icons and widgets, disable tiling margins and standard click to show desktop | Window Manager keys |
| `trackpad` | Three-finger drag for built-in and Bluetooth trackpads | Both drag preferences |
| `screenshots` | PNG to `~/Pictures/Screenshots` | Location and format; folder and images remain |
| `menu-bar` | Compact clock and Control Center choices for Bluetooth, AirDrop, display, sound and playback | Clock and current-host controls; not third-party icons |

Before writing preferences, the command saves just that group's prior keys in `~/.local/state/homelab/workstation/GROUP.before.json`. Keep it private. An unreadable domain or an existing backup blocks a new apply. A failed write can leave partial changes. Restore uses the saved values, deleting overrides that were absent; it can overwrite later changes to the same keys. Review first, verify afterward, then archive the backup outside that directory before another apply. No service is restarted. Some changes appear only at next login and can vary by macOS version.

## Assets, not preferences

These two choices stage new files only. They refuse existing target files. Keep the printed file list. Don't use `restore-defaults` for either.

- `nix run 'path:.#workstation' -- apply sublime` copies the Ink Adaptive theme and color scheme to the existing Sublime Text `Packages/User` directory. Record the current choices, then select Homelab Ink in the theme and color scheme menus. To undo, reselect the previous pair and remove only the two staged files. No preferences file is patched.
- `nix run 'path:.#workstation' -- apply helium` copies writable `Ink` and `New Tab` directories under `~/Applications/Homelab/Helium/`. The [Helium guide](../../docs/desktop-setup.md#helium) covers preview, enabling and removing each. No browser profile is edited.
