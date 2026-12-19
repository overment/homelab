"""Run in an empty build directory with only media-tools on PATH."""

import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch


def run(*args):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE).stdout


def streams(path):
    info = run('ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path)
    return {s['codec_type']: s for s in json.loads(info)['streams']}


def synthetic_media():
    ffmpeg = ('ffmpeg', '-nostdin', '-v', 'error')
    run(*ffmpeg, '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=10:d=1',
        '-f', 'lavfi', '-i', 'sine=duration=1', '-ac', '2',
        '-c:v', 'mpeg4', '-c:a', 'aac', 'sample.mp4')
    source = streams('sample.mp4')
    assert source['video']['nb_frames'] == '10' and source['audio']['channels'] == 2

    run(*ffmpeg, '-i', 'sample.mp4', '-frames:v', '1', 'frame.png')
    frame = streams('frame.png')['video']
    assert (frame['codec_name'], frame['width'], frame['height']) == ('png', 160, 90)
    run(*ffmpeg, '-i', 'sample.mp4', '-vn', '-ac', '1', '-ar', '16000', 'mono.wav')
    audio = streams('mono.wav')['audio']
    assert (audio['channels'], audio['sample_rate']) == (1, '16000')
    assert float(audio['duration']) >= 1


def saved_item(fixture):
    sample = Path('sample.mp4').resolve()
    size = sample.stat().st_size
    info = json.loads(fixture.read_text())
    info['formats'][0].update(url=sample.as_uri(), filesize=size)
    Path('local.info.json').write_text(json.dumps(info))
    # File URLs are only for this trusted, local fixture. No platform extractor.
    cli = ('yt-dlp', '--ignore-config', '--no-plugin-dirs', '--no-update',
           '--no-remote-components', '--no-cache-dir', '--no-cookies',
           '--no-cookies-from-browser', '--use-extractors', '^youtube$',
           '--no-playlist', '--playlist-items', '1', '--enable-file-urls',
           '--load-info-json', 'local.info.json', '-o', 'item.%(ext)s')
    probe = subprocess.run((*cli, '--verbose', '--simulate', '--dump-single-json'),
                           check=True, text=True, capture_output=True)
    metadata = json.loads(probe.stdout)
    assert (metadata['id'], metadata['title'], metadata['filesize']) == (
        'sample', 'One synthetic second', size)
    run(*cli, '--skip-download', '--write-subs', '--sub-langs', 'en')
    assert Path('item.en.vtt').read_text() == info['subtitles']['en'][0]['data']
    assert not Path('item.mp4').exists()

    # yt-dlp can return zero when it skips an oversized file. Check the files.
    refused = run(*cli, '--max-filesize', str(size - 1))
    assert 'larger than max-filesize' in refused and not list(Path().glob('item.mp4*'))
    run(*cli, '-f', f'best[ext=mp4][filesize<={size}]', '--max-filesize', str(size))
    assert Path('item.mp4').read_bytes() == sample.read_bytes()
    return probe.stderr.splitlines()


def check_solver(debug):
    # Do not inject these imports into the CLI. Its own wrapper must find EJS.
    sys.path.extend(sys.argv[2:])
    from yt_dlp import YoutubeDL
    from yt_dlp.extractor.youtube import YoutubeIE
    from yt_dlp.extractor.youtube.jsc._builtin import ejs
    from yt_dlp.extractor.youtube.jsc._director import initialize_jsc_director

    with YoutubeDL({'cachedir': False, 'remote_components': []}) as ydl:
        ie = YoutubeIE(ydl)
        deno = initialize_jsc_director(ie).providers['Deno']
        assert deno.is_available()
        version = run('deno', '--version').split()[1]
        assert f'[debug] JS runtimes: deno-{version}' in debug, debug
        assert any(f'yt_dlp_ejs-{ejs.vendor.VERSION}' in line for line in debug), debug
        lib, core = deno._lib_script, deno._core_script
        for script in (lib, core):
            assert script.source == ejs.ScriptSource.PYPACKAGE
            assert script.version == ejs.vendor.VERSION
        js = '\n'.join([lib.code, 'Object.assign(globalThis, lib);', core.code,
                       'console.log(typeof jsc);'])
        assert deno._run_js_runtime(js).strip() == 'function'

        # A fresh provider with no EJS and no warm npm cache must fail locally.
        with patch.object(ejs, '_has_ejs', False):
            missing = initialize_jsc_director(ie).providers['Deno']
            try:
                missing._lib_script
            except ejs.JsChallengeProviderRejectedRequest:
                assert not missing.is_available()
            else:
                raise AssertionError('unexpected fallback for missing EJS')


synthetic_media()
check_solver(saved_item(Path(sys.argv[1])))
