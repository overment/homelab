"""Change one group of login-user preferences, or stage assets without enabling them."""
import argparse
import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

home = Path.home()
state = home / '.local/state/homelab/workstation'
screens = home / 'Pictures/Screenshots'
editor = home / 'Library/Application Support/Sublime Text/Packages/User'
helium = home / 'Applications/Homelab/Helium'
groups = {
    'dialogs': {
        'NSGlobalDomain': {
            'NSNavPanelExpandedStateForSaveMode': True, 'NSNavPanelExpandedStateForSaveMode2': True,
            'PMPrintingExpandedStateForPrint': True, 'PMPrintingExpandedStateForPrint2': True,
        },
    },
    'finder': {
        'NSGlobalDomain': {'AppleShowAllExtensions': True},
        'com.apple.finder': {
            'FXPreferredViewStyle': 'Nlsv', 'FXDefaultSearchScope': 'SCcf', '_FXSortFoldersFirst': True,
            'ShowPathbar': True, 'ShowStatusBar': True, 'AppleShowAllFiles': False,
        },
        'com.apple.desktopservices': {'DSDontWriteNetworkStores': True},
    },
    'dock': {
        'com.apple.dock': {
            'mru-spaces': False, 'show-recents': False, 'magnification': False, 'tilesize': 40,
            'autohide': True, 'autohide-delay': 0.1, 'autohide-time-modifier': 0.2,
        },
    },
    'windows': {
        'com.apple.WindowManager': {
            'EnableStandardClickToShowDesktop': False, 'EnableTiledWindowMargins': False,
            'StandardHideDesktopIcons': True, 'StandardHideWidgets': True,
        },
    },
    'trackpad': {
        'com.apple.AppleMultitouchTrackpad': {'TrackpadThreeFingerDrag': True},
        'com.apple.driver.AppleBluetoothMultitouch.trackpad': {'TrackpadThreeFingerDrag': True},
    },
    'screenshots': {'com.apple.screencapture': {'location': str(screens), 'type': 'png'}},
    'menu-bar': {
        'com.apple.menuextra.clock': {'ShowSeconds': False, 'ShowDayOfWeek': False, 'ShowDate': 2},
        'com.apple.controlcenter': dict.fromkeys(['Bluetooth', 'AirDrop', 'Display', 'Sound', 'NowPlaying'], 24),
    },
}


def defaults(domain, action, *args):
    host = ['-currentHost'] if domain == 'com.apple.controlcenter' else []
    return subprocess.run(['/usr/bin/defaults', *host, action, domain, *args],
                          check=True, capture_output=True).stdout


kinds = {bool: '-bool', int: '-int', float: '-float', str: '-string'}


def snapshot(settings):
    saved = {}
    for domain, keys in settings.items():
        # Never mistake an unreadable domain for a set of absent preferences.
        existing = plistlib.loads(defaults(domain, 'export', '-'))
        saved[domain] = {key: existing.get(key) for key in keys}
        if any(v is not None and type(v) not in kinds for v in saved[domain].values()):
            raise ValueError(f'Unsupported preference type in {domain}')
    return saved


def matches(previous, value):
    if type(previous) is not type(value):
        return False
    # defaults stores -float at single precision.
    return abs(previous - value) < 1e-6 if isinstance(value, float) else previous == value


def preferences(group, restore):
    settings = groups[group]
    current = snapshot(settings)
    backup = state / f'{group}.before.json'
    if restore:
        saved = json.loads(backup.read_text())
        if (saved.keys() != settings.keys() or
                any(saved[d].keys() != keys.keys() for d, keys in settings.items()) or
                any(v is not None and type(v) not in kinds for keys in saved.values() for v in keys.values())):
            raise ValueError('Backup does not match this group; review before restoring')
        settings = saved
    else:
        state.mkdir(parents=True, exist_ok=True)
        # Stop rather than replacing the original baseline on a second apply.
        with backup.open('x') as out:
            json.dump(current, out, indent=2)
        if group == 'screenshots':
            screens.mkdir(parents=True, exist_ok=True)
    for domain, keys in settings.items():
        for key, value in keys.items():
            if matches(current[domain][key], value):
                continue
            if value is None:
                defaults(domain, 'delete', key)
            else:
                defaults(domain, 'write', key, kinds[type(value)], str(value))
    actual = snapshot(settings)
    for domain, keys in settings.items():
        for key, target in keys.items():
            if not matches(actual[domain][key], target):
                raise RuntimeError(f'Could not verify {domain} {key}')
    print(f'Verified {group}. Keep the backup private: {backup}')


def stage(files):
    for dest in files:
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
    for dest, src in files.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with src.open('rb') as source, dest.open('xb') as out:
            shutil.copyfileobj(source, out)
        print(dest)


def main():
    parser = argparse.ArgumentParser(prog='workstation')
    parser.add_argument('action', choices=['apply', 'restore-defaults'])
    parser.add_argument('group', choices=[*groups, 'sublime', 'helium'])
    args = parser.parse_args(sys.argv[4:])
    if os.getuid() == 0:
        parser.error('Run as your login user')
    os.umask(0o077)
    if args.group in groups:
        preferences(args.group, args.action == 'restore-defaults')
    elif args.action != 'apply':
        parser.error('Remove staged files manually; no preferences changed')
    elif args.group == 'sublime':
        if not editor.is_dir():
            parser.error('No Sublime user folder')
        stage({editor / 'Homelab-Ink.sublime-color-scheme': Path(sys.argv[2]),
               editor / 'Homelab-Ink.sublime-theme': Path(sys.argv[3])})
    else:
        # Chromium writes a theme cache; give it writable copies, not store links.
        stage({helium / name / src.name: src for name in ('Ink', 'New Tab')
               for src in (Path(sys.argv[1]) / name).iterdir()})


if __name__ == '__main__':
    main()
