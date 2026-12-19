"""Operator-only offline compiler control. Run from empty scratch outside any project."""

import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


PIN = '1.92.0'
TOOLCHAIN = f'{PIN}-aarch64-apple-darwin'
TIMEOUT = 15


class Blocked(Exception):
    """Only fixed reasons leave the sandbox."""


def present(path):
    try:
        path.lstat()  # A dangling link is not an absent marker.
        return True
    except FileNotFoundError:
        return False


def reject_checkout(directory, *, cargo=False):
    for parent in (directory, *directory.parents):
        if present(parent / '.git'):
            raise Blocked('checkout')
        # Cargo discovers configuration and workspaces above the invocation directory.
        if cargo and (present(parent / '.cargo') or present(parent / 'Cargo.toml')):
            raise Blocked('cargo-ancestor')


def compiler_bin(root):
    for parent in reversed(root.parents):
        if not stat.S_ISDIR(parent.lstat().st_mode):
            raise Blocked('linked-or-invalid-root')
    toolchains = root / 'toolchains'
    tools = toolchains / TOOLCHAIN / 'bin'
    for path in (root, toolchains, tools.parent, tools, tools / 'rustc', tools / 'cargo'):
        info = path.lstat()
        if path.parent == tools:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise Blocked('linked-or-invalid-binary')
        elif not stat.S_ISDIR(info.st_mode):
            raise Blocked('linked-or-invalid-root')
        if os.access(path, os.W_OK) or not os.access(path, os.R_OK | os.X_OK):
            raise Blocked('unsafe-access')
    reject_checkout(tools)
    return tools


def run(command, cwd, env):
    version = command[1] == '--version'
    with subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True,
                          stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if version else subprocess.DEVNULL) as child:
        try:
            # A normal version line fits in the pipe. A flooding writer times out.
            if child.wait(timeout=TIMEOUT):
                raise Blocked('command-failed')
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                child.kill()
            raise Blocked('timeout')
        if version:
            os.set_blocking(child.stdout.fileno(), False)
            output = child.stdout.read(1025)
            expected = command[0].name.encode() + b' ' + re.escape(PIN.encode())
            if not output or len(output) > 1024 or not re.fullmatch(expected + rb'( \([^\r\n]+\))?\n?', output):
                raise Blocked('wrong-' + command[0].name + '-version')


def probe(private, root):
    home = private / 'home'
    home.mkdir()
    if root is None:
        root = home / '.rustup'
    tools = compiler_bin(root)
    work = private / 'crate'
    for directory in (work, private / 'tmp', private / 'cargo', private / 'target'):
        directory.mkdir()
    (work / 'Cargo.toml').write_text('[package]\nname = "probe"\nversion = "0.1.0"\nedition = "2021"\n'
                                     '[lib]\npath = "lib.rs"\n[workspace]\n')
    (work / 'Cargo.lock').write_text('version = 4\n\n[[package]]\nname = "probe"\nversion = "0.1.0"\n')
    (work / 'lib.rs').write_text('pub fn answer() -> u32 { 42 }\n')
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'HOME': home, 'TMPDIR': private / 'tmp',
           'CARGO_HOME': private / 'cargo', 'CARGO_TARGET_DIR': private / 'target',
           'CARGO_NET_OFFLINE': 'true', 'RUSTUP_HOME': root, 'RUSTUP_AUTO_INSTALL': '0',
           'RUSTC': tools / 'rustc'}
    for name in ('rustc', 'cargo'):
        run([tools / name, '--version'], work, env)
    run([tools / 'cargo', 'check', '--frozen', '--offline', '--lib'], work, env)
    for path in (private / 'target/debug/deps').glob('libprobe-*.rmeta'):
        info = path.lstat()
        if stat.S_ISREG(info.st_mode) and info.st_size:
            return
    raise Blocked('no-check-output')


def main(args):
    if args and (len(args) != 2 or args[0] != '--approved-read-only-root'):
        print('usage: rust_job_probe.py [--approved-read-only-root ABSOLUTE]', file=sys.stderr)
        return 2
    case = 'approved' if args else 'default'
    try:
        scratch = Path.cwd()
        if ':' in str(scratch) or any(scratch.iterdir()):
            raise Blocked('need-empty-scratch')
        reject_checkout(scratch, cargo=True)
        root = None
        if args:
            root = Path(args[1])
            if (root.anchor != '/' or str(root) != args[1] or
                    '..' in root.parts or ':' in args[1] or root == scratch or root in scratch.parents):
                raise Blocked('invalid-root')
        with tempfile.TemporaryDirectory(dir=scratch) as private:
            probe(Path(private), root)
    except Blocked as error:
        print(f'{case}: blocked ({error})')
    except FileNotFoundError:
        print(f'{case}: blocked (missing-input)')
    except OSError:
        print(f'{case}: blocked (unusable-input)')
    else:
        print(f'{case}: rustc {PIN}, cargo {PIN}, synthetic frozen check passed')
        return 0
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
