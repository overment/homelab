"""Opt-in fetch. Only the checkout supplies paths, sizes and hashes."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

MODELS = json.loads(Path(__file__).with_name('models.json').read_text())


def verify(folder, model):
    files = model['files']
    if not {'config.json', 'tokenizer.json', 'tokenizer_config.json'} <= files.keys() or not any(
        name.endswith('.safetensors') for name in files
    ):
        raise ValueError('incomplete pin')
    if folder.is_symlink() or {p.name for p in folder.iterdir()} != files.keys():
        raise ValueError('unexpected model directory contents')
    for name, (size, sha) in files.items():
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError(f'invalid file or size: {name}')
        digest = hashlib.sha256()
        with path.open('rb') as f:
            while block := f.read(1024 * 1024):
                digest.update(block)
        if digest.hexdigest() != sha:
            raise ValueError(f'SHA-256 mismatch: {name}')


def fetch(folder, model):
    folder.mkdir(mode=0o700)  # Never update an existing copy, even on a retry.
    base = f"https://huggingface.co/{model['repo']}/resolve/{model['revision']}"
    for name, (size, _) in model['files'].items():
        print(f'Fetching {name} ({size} bytes)', file=sys.stderr, flush=True)
        subprocess.run([
            'curl', '-q', '--proto', '=https', '-fsSL', '--retry', '3',
            '--max-filesize', str(size), '-o', folder / name, f'{base}/{name}',
        ], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('fetch', 'verify'))
    parser.add_argument('model', choices=MODELS)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    model = MODELS[args.model]
    try:
        if args.action == 'fetch':
            fetch(args.folder, model)
        verify(args.folder, model)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f'weights: {error}')
    print(f"Verified {model['repo']} @ {model['revision']} ({model['license']})")
