"""Install the signed client or just the server. No system switch or public listener."""
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

HOME = Path.home()
STATE = HOME / '.local/state/homelab/rex'
CLI = HOME / '.local/bin/rex'
APP = Path('/Applications/Rex.app')
HELPER = Path('Contents/Helpers/Rex Server.rex')
DOMAIN = 'com.superlogical.rex'


def run(*args, **kwargs):
    return sp.run(args, check=True, stdout=sp.PIPE, **kwargs).stdout


def verify(bundle, identifier):
    requirement = f'=anchor apple generic and identifier "{identifier}" and certificate leaf[subject.OU] = "AG92C3PT77"'
    run('/usr/bin/codesign', '--verify', '--strict', '-R', requirement, bundle)


def install_bundle(dmg, desktop):
    server_dir = HOME / '.local/share/homelab'
    dest = APP if desktop else server_dir / 'Rex Server.rex'
    identifier = DOMAIN if desktop else DOMAIN + '.server'
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as mount, tempfile.TemporaryDirectory(dir=dest.parent) as stage:
            run('/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-mountpoint', mount, dmg)
            try:
                app = Path(mount) / 'Rex.app'
                verify(app, DOMAIN)
                run('/usr/sbin/spctl', '--assess', '--type', 'execute', app)
                copy = Path(stage) / dest.name
                run('/usr/bin/ditto', app if desktop else app / HELPER, copy)
                verify(copy, identifier)
                if dest.exists() or dest.is_symlink():
                    raise FileExistsError(dest)
                copy.rename(dest)
            finally:
                run('/usr/bin/hdiutil', 'detach', mount)
    verify(dest, identifier)
    server = dest / HELPER if desktop else dest
    verify(server, DOMAIN + '.server')
    return server / 'Contents/MacOS/rex'


def install(dmg, desktop):
    binary = install_bundle(dmg, desktop)
    CLI.parent.mkdir(parents=True, exist_ok=True)
    if CLI.resolve() != binary.resolve():
        CLI.symlink_to(binary)  # refuses to overwrite a different executable
    print(run(CLI, 'version').decode().splitlines()[0], 'desktop' if desktop else 'server only')


def configure(template, theme):
    config = template.read_text()
    if theme:
        config += appearance_action(theme)
    write_config(config, STATE)


def write_config(config, state, *, managed_cli=None):
    cli = managed_cli or CLI
    dest = HOME / '.config/rex/init.lua'
    dest.parent.mkdir(parents=True, exist_ok=True)
    last = state / 'init.last'
    if dest.is_symlink() or (dest.exists() and dest.read_text() != config and
                             (not last.is_file() or dest.read_bytes() != last.read_bytes())):
        raise SystemExit(f'Keeping existing Rex config: {dest}. Merge manually.')
    with tempfile.TemporaryDirectory(dir=dest.parent) as stage:
        draft = Path(stage) / 'init.lua'
        draft.write_text(config)
        run(cli, 'config', 'check', draft)
        draft.replace(dest)
    last.write_text(config)
    if managed_cli is None:
        run(cli, 'server', 'start')
    run(cli, '--autostart=false', 'config', 'reload')


# Use supported client actions rather than editing the running application's plist.
SETTINGS = {
    'interface.appearance.scheme': 'dark', 'interface.appearance.style': 'classic',
    'interface.appearance.tint': True, 'interface.toolbar.auto_hide_toolbar': 'hidden',
    'interface.tabs.color': 'never', 'interface.tabs.count': 0,
    'interface.panes.density': 'compact', 'interface.panes.headers': 'on_hover',
    'interface.pane_padding.horizontal': 20, 'interface.pane_padding.vertical': 16,
    'interface.active_panes.active_border': False, 'interface.animation.style': 'snappy',
    'terminal.typography.font': 'JetBrains Mono', 'terminal.typography.size': 14,
    'terminal.typography.line_height': 10, 'terminal.advanced_fonts.ligatures': False,
    'terminal.colors.display_p3': False, 'terminal.colors.contrast': False,
    'terminal.colors.palette': False, 'terminal.cursor.blink': 'off',
    'terminal.cursor.style': 'bar', 'terminal.cursor.shaders': False,
    'terminal.keyboard.option': 'left_sends_alt',
}


def appearance_action(theme, brand='Homelab'):
    # User-triggered client actions work without enabling Remote Control.
    rows = '\n'.join(f'    rex.client.queue("client.setting.{key}", {{ value = {json.dumps(value)} }})'
                     for key, value in SETTINGS.items())
    return f'''
rex.action{{
  name = '{brand.lower()}_ink', title = 'Apply {brand} Ink', category = '{brand}',
  run = function(ctx)
    assert(ctx.origin == 'palette' or ctx.origin == 'key', 'Choose Apply {brand} Ink in Rex')
{rows}
    rex.client.queue('client.theme.import', {{
      path = {json.dumps(str(theme), ensure_ascii=False)},
    }})
  end,
}}
'''


def backup(state, brand):
    before = state / 'appearance.before.plist'
    if not before.exists():
        data = sp.run(['/usr/bin/defaults', 'export', DOMAIN, '-'], capture_output=True)
        if data.returncode == 0:
            before.write_bytes(data.stdout)
    print(f'In a local Rex tab press Cmd-Shift-P and choose Apply {brand} Ink.')


def main():
    if os.getuid() == 0 or sys.argv[4:] not in (['--desktop'], ['--server']):
        raise SystemExit('As the login user: rex-setup --desktop | --server')
    os.umask(0o077)
    dmg, terminal, template = map(Path, sys.argv[1:4])
    desktop = sys.argv[4] == '--desktop'
    STATE.mkdir(parents=True, exist_ok=True)
    install(dmg, desktop)
    configure(template, terminal / 'Homelab-Ink' if desktop else None)
    if desktop:
        backup(STATE, 'Homelab')


if __name__ == '__main__':
    main()
