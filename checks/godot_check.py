"""Offline Godot 4 smoke checks. Use only a trusted engine and independently verified pins."""

import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import tempfile


SECONDS = 10
VERSION = rb'[0-9]+\.[0-9]+(?:\.[0-9]+)?\.(?:stable|(?:alpha|beta|rc|dev)[0-9]*)(?:\.[a-zA-Z0-9_-]+)+'
PROJECT = '''config_version=5
[application]
config/name="Readiness"
[display]
window/size/viewport_width=128
window/size/viewport_height=128
[debug]
file_logging/enable_file_logging=false
'''
SMOKE = '''extends SceneTree

func _initialize():
    call_deferred("probe")

func probe():
    var mode = OS.get_cmdline_user_args()[0]
    var home = OS.get_environment("HOME")
    if not ProjectSettings.globalize_path("user://").begins_with(home + "/"):
        quit(12)
        return
    await process_frame
    var proof = mode.to_utf8_buffer()
    if mode == "headless":
        if DisplayServer.get_name() != "headless":
            quit(12)
            return
    else:
        if DisplayServer.get_name() == "headless" or DisplayServer.get_screen_count() < 1 or not DisplayServer.window_can_draw():
            quit(10)
            return
        RenderingServer.set_default_clear_color(Color.RED)
        await RenderingServer.frame_post_draw
        if mode == "capture":
            var image = root.get_texture().get_image()
            if image == null or image.is_empty():
                quit(10)
                return
            image.resize(16, 16, Image.INTERPOLATE_NEAREST)
            image.convert(Image.FORMAT_RGBA8)
            proof = image.get_data()
    var output = FileAccess.open(home.path_join("proof"), FileAccess.WRITE)
    if output == null:
        quit(11 if FileAccess.get_open_error() == ERR_FILE_NO_PERMISSION else 12)
        return
    output.store_buffer(proof)
    output.close()
    quit(0)
'''


def timeout(*_):
    raise TimeoutError


def identify(path, digest):
    if not path:
        return 'missing'
    if not path.is_absolute():
        return 'invalid'
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        return 'invalid'
    if not os.access(path, os.X_OK):
        return 'denied'
    sha = hashlib.sha256()
    with path.open('rb') as binary:
        for chunk in iter(lambda: binary.read(1 << 20), b''):
            sha.update(chunk)
    if sha.hexdigest() != digest:
        return 'untrusted'
    return 'verified'


def run(options, home, mode):
    env = {'HOME': str(home), 'CFFIXED_USER_HOME': str(home), 'TMPDIR': str(home),
           'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}
    if mode == 'version':
        args = ['--headless', '--version']
    else:
        (home / 'project.godot').write_text(PROJECT)
        (home / 'smoke.gd').write_text(SMOKE)
        args = ['--path', '.', '--script', 'res://smoke.gd', '--', mode]
        if mode == 'headless':
            args.insert(0, '--headless')
    child = subprocess.Popen([options.engine, *args], cwd=home, env=env, umask=0o077,
                             stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdout=subprocess.PIPE if mode == 'version' else subprocess.DEVNULL,
                             start_new_session=True)
    try:
        version = b''
        if child.stdout:
            with child.stdout:
                version = child.stdout.read(130)
            if len(version) == 130:
                return 'unknown'
        code = child.wait()
        if mode == 'version':
            version = version.removesuffix(b'\n')
            if code or not re.fullmatch(VERSION, version):
                return 'unknown'
            return 'verified' if version == options.version.encode() else 'incompatible'
        if code:
            if code == 10 and mode in ('display', 'capture'):
                return 'unavailable'
            return 'denied' if code == 11 else 'unknown'
        proof = home / 'proof'
        info = proof.lstat()
        expected = b'\xff\0\0\xff' * 256 if mode == 'capture' else mode.encode()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077
                or info.st_uid != os.getuid() or info.st_size != len(expected)):
            return 'unknown'
        return 'verified' if proof.read_bytes() == expected else 'unknown'
    finally:
        if child.returncode is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                child.kill()
            child.wait(timeout=1)


def observe(args, mode):
    signal.alarm(SECONDS)
    try:
        if mode == 'executable':
            return identify(args.engine, args.sha256)
        with tempfile.TemporaryDirectory(prefix='godot-', dir=os.environ.get('TMPDIR')) as root:
            return run(args, Path(root).resolve(), mode)
    except (TimeoutError, subprocess.TimeoutExpired):
        return 'timeout'
    except PermissionError:
        return 'denied'
    except FileNotFoundError:
        return 'missing' if mode == 'executable' else 'unknown'
    except OSError as error:
        if error.errno in (errno.ENOEXEC, getattr(errno, 'EBADARCH', 86)):
            return 'incompatible'
        return 'unknown'
    finally:
        signal.alarm(0)


def check(args):
    facts = dict(pin='missing', executable='unknown', version='unknown', headless='unknown',
                 display='unknown' if args.display else 'not-tested',
                 capture='unknown' if args.capture else 'not-tested')
    if args.version is None or args.sha256 is None:
        return facts
    version = os.fsencode(args.version)
    if (not re.fullmatch('[a-f0-9]{64}', args.sha256) or len(version) > 128
            or not version.startswith(b'4.') or not re.fullmatch(VERSION, version)):
        facts['pin'] = 'invalid'
        return facts
    facts['pin'] = 'valid'
    for mode in ('version', 'headless', 'display', 'capture'):
        if facts[mode] == 'not-tested':
            continue
        # A replacement since --version must not inherit that result.
        facts['executable'] = observe(args, 'executable')
        if facts['executable'] != 'verified':
            break
        facts[mode] = observe(args, mode)
        if mode == 'version' and facts[mode] != 'verified':
            break
    return facts


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'invalid request\n')


if __name__ == '__main__':
    parser = Parser(allow_abbrev=False, description=__doc__)
    parser.add_argument('--engine', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--version')
    parser.add_argument('--display', action='store_true')
    parser.add_argument('--capture', action='store_true')
    signal.signal(signal.SIGALRM, timeout)
    report = check(parser.parse_args())
    print(json.dumps(report))
    raise SystemExit(0 if set(report.values()) <= {'valid', 'verified', 'not-tested'} else 1)
