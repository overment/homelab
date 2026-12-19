"""Local MLX transcription. Only the prepare subcommand uses the network."""

import argparse
import ctypes
import errno
import json
import math
import os
import shlex
import signal
import stat
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout, suppress
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from local_media import RATE, decode, waveform
from models import MODELS, prepare, verify

# Pinned cohere_asr_v2.prompt_tokens and mlx_whisper.tokenizer.LANGUAGES.
# Validate before importing either engine, even on digital silence.
COHERE = set("auto ar de el en es fr it ja ko nl pl pt vi zh".split())
LANGUAGES = """auto af am ar as az ba be bg bn bo br bs ca cs cy da de el en es et eu fa fi fo
fr gl gu ha haw he hi hr ht hu hy id is it ja jw ka kk km kn ko la lb ln lo lt lv mg mi mk ml
mn mr ms mt my ne nl nn no oc pa pl ps pt ro ru sa sd si sk sl sn so sq sr su sv sw ta te tg
th tk tl tr tt uk ur uz vi yi yo yue zh""".split()


class AlignmentError(ValueError):
    """Only a failed word alignment can justify retrying an inference."""


def deny_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise PermissionError("network disabled during transcription")


def timed_segments(chunks, duration, *, whisper):
    # Both engines supply absolute word times. Only Cohere reports contiguous
    # decoding windows. Whisper omits pauses and can emit empty placeholders.
    segments = []
    cursor = 0
    for chunk in chunks:
        text = chunk["text"].strip()
        if whisper and not text and not chunk["words"]:
            continue
        start, end = chunk["start"], chunk["end"]
        if not cursor <= start < end <= duration + 1 / RATE or (not whisper and start != cursor):
            raise ValueError("invalid or discontinuous segment times")
        cursor = end
        end = min(end, duration)
        words = []
        previous = start
        for item in chunk["words"]:
            left, right = item["start"], item["end"]
            word = item["word"].strip()
            if not word or not previous <= left < right <= cursor or left >= end:
                raise AlignmentError("invalid word or source offset")
            words.append({"word": word, "start": left, "end": min(right, end)})
            previous = right
        if (not text and words) or (not words and any(c.isalnum() for c in text)):
            raise AlignmentError("missing transcript or word alignment")
        if text:
            segments.append({"start": start, "end": end, "text": text, "words": words})
    if not whisper and not math.isclose(cursor, duration, abs_tol=1 / RATE):
        raise ValueError("incomplete segment coverage")
    return segments


def infer(directory, audio, language, mode, whisper):
    if whisper:
        import mlx_whisper

        return mlx_whisper.transcribe(
            audio, path_or_hf_repo=str(directory.resolve()), verbose=None,
            language=None if language == "auto" else language,
            word_timestamps=True, temperature=0.0,
        )["segments"]

    from mlx_audio.stt import load_model

    # A Path, unlike a string, bypasses the repository resolver in mlx-audio.
    engine = load_model(directory, strict=True)
    try:
        return engine.generate(
            audio=audio, language=language, transcript_mode=mode, word_timestamps=True,
        ).segments
    except ValueError as error:
        # Only these unchained errors from the pinned v2 CTC aligner are safe
        # to retry. Never match fragments of arbitrary exception messages.
        if type(error) is not ValueError or error.__context__ or error.__cause__:
            raise
        if error.args in (
            ("Not enough audio frames for the transcript's CTC labels",),
            ("No feasible word boundary alignment for this transcript",),
        ):
            raise AlignmentError("Cohere word alignment failed") from None
        raise


def recognize(args, pcm, duration, backend, directory):
    if pcm.count(0) == len(pcm):
        return []
    whisper = backend == "whisper"
    # Bound each inference before creating any output. Model diagnostics and
    # exception messages can contain transcript tokens, so keep them private.
    signal.alarm(3600)
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            chunks = infer(directory, waveform(pcm), args.language, args.mode, whisper)
    except AlignmentError:
        raise
    except Exception as error:
        raise RuntimeError(f"{backend} inference failed ({type(error).__name__})") from None
    finally:
        signal.alarm(0)
    return timed_segments(chunks, duration, whisper=whisper)


def attempt(args, pcm, backend, directory, reason):
    print(f"requested={args.model} actual={backend} reason={reason}", file=sys.stderr)
    model = MODELS[backend]
    try:
        verify(model, directory)
    except ValueError as error:
        directory = directory.absolute()  # Path drops the ./ from ./-snapshot.
        command = shlex.join(["transcribe-local", "prepare", "--model", backend, "--model-dir", str(directory)])
        if not directory.parent.is_dir():
            command = f"mkdir -p -m 700 {shlex.quote(str(directory.parent))} && {command}"
        raise ValueError(f"{error}; move any existing snapshot aside, then run: {command}") from None
    duration = len(pcm) / (2 * RATE)
    segments = recognize(args, pcm, duration, backend, directory)
    return {
        "backend_requested": args.model,
        "backend_actual": backend,
        "reason": reason,
        "model": model.repo,
        "revision": model.revision,
        "mode": "default" if backend == "whisper" else args.mode,
        "language_requested": args.language,
        "audio_stream": args.audio_stream,
        "duration": duration,
        "text": "\n".join(segment["text"] for segment in segments),
        "segments": segments,
    }


def transcribe(args, pcm):
    fallback = args.whisper_dir and not args.no_fallback and args.model != "whisper"
    if args.model != "whisper" and args.language not in COHERE:
        if not fallback:
            raise ValueError("unsupported Cohere language; request Whisper or supply --whisper-dir")
        reason = "unsupported_language"
    else:
        try:
            return attempt(args, pcm, args.model, args.model_dir, "requested")
        except AlignmentError:
            if not fallback:
                raise
            reason = "cohere_alignment"
    return attempt(args, pcm, "whisper", args.whisper_dir, reason)


def prepared(model):
    return Path.home() / ".local" / "share" / "transcribe-local" / model


def check_destination(args, directory):
    destination = directory.resolve()
    for snapshot in (args.model_dir, args.whisper_dir, *map(prepared, MODELS)):
        if snapshot is None:
            continue
        # Also compare inodes: a Mac may ignore case in directory names.
        parents = (destination, *destination.parents)
        if destination.is_relative_to(snapshot.resolve()) or (
            snapshot.is_dir() and any(p.exists() and p.samefile(snapshot) for p in parents)
        ):
            raise ValueError("keep output outside the model directory")


def rename_new(source_fd, source, target_fd, target):
    # macOS renameatx_np with RENAME_EXCL (sys/stdio.h). os.rename can
    # overwrite an existing entry, even an empty directory or a broken link.
    rename = ctypes.CDLL(None, use_errno=True).renameatx_np
    if rename(source_fd, os.fsencode(source), target_fd, os.fsencode(target), 0x00000004):
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number), target)


def open_directory(handles, name, *, parent=None, flags=0):
    if parent is not None:
        flags |= os.O_NOFOLLOW
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | flags, dir_fd=parent)
    handles.callback(os.close, fd)
    return fd


def same_entry(parent, name, fd, source=None):
    try:
        expected = os.fstat(fd) if source is None else os.stat(source, dir_fd=fd, follow_symlinks=False)
        return os.path.samestat(os.stat(name, dir_fd=parent, follow_symlinks=False), expected)
    except FileNotFoundError:
        return False


def take_back(parent, name, stage, scratch, fd, source=None):
    # A public or staged name can be reused. Check both before and after the
    # move so a concurrent replacement stays at its original name.
    while same_entry(parent, name, fd, source):
        temporary = scratch / f".transcribe-{uuid4().hex}"
        try:
            rename_new(parent, name, stage, temporary.name)
        except FileExistsError:
            continue
        except FileNotFoundError:
            if same_entry(parent, name, fd, source):
                raise
            return
        if same_entry(stage, temporary.name, fd, source):
            return temporary
        try:
            rename_new(stage, temporary.name, parent, name)
        except OSError as error:
            raise RuntimeError(f"cannot restore concurrent replacement of {name}; recover it at {temporary}") from error
        return


def retract(parent, name, stage, scratch, fd, *, source=None):
    temporary = take_back(parent, name, stage, scratch, fd, source)
    if temporary is not None:
        os.unlink(temporary.name, dir_fd=stage)


def retract_output(parent, path, stage, scratch, fd):
    name = path.name
    try:
        retract(parent, name, stage, scratch, fd)
    except OSError:
        # Staging can disappear or lose permissions while open. Retry in a
        # fresh directory only if our public link still needs to come down.
        if not same_entry(parent, name, fd):
            raise
        with ExitStack() as handles:
            fresh, temporary = create_stage(handles, parent, path.parent)
            retract(parent, name, fresh, temporary, fd)


def remove_stage(parent, path, stage):
    if same_entry(parent, path.name, stage):
        try:
            os.rmdir(path.name, dir_fd=parent)
        except OSError:  # Never recursively remove a nonempty directory.
            print(f"could not remove staging directory; inspect {path}", file=sys.stderr)


def transcript_paths(directory, prefix=""):
    return [directory / f"{prefix}transcript.{ext}" for ext in ("json", "txt")]


def owned_with_mode(fd, mode):
    info = os.fstat(fd)
    return info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == mode


def create_private_directory(handles, parent, path):
    os.mkdir(path.name, mode=0o700, dir_fd=parent)
    fd = open_directory(handles, path.name, parent=parent)
    # mkdir and open are separate. Never chmod or clean up an unsafe replacement.
    if not owned_with_mode(fd, 0o700) or os.listdir(fd):
        raise ValueError(f"unsafe or nonempty directory: {path}")
    return fd


def create_stage(handles, parent, base):
    scratch = base / f".transcribe-{uuid4().hex}"
    stage = create_private_directory(handles, parent, scratch)
    handles.callback(remove_stage, parent, scratch, stage)
    return stage, scratch


def retract_directory(parent, directory, fd, staged):
    if not same_entry(parent, directory.name, fd):
        return
    # Leave competing entries in place once our links are gone. If access
    # was revoked mid-pair, move the pinned directory aside without chmod.
    with suppress(PermissionError):
        if os.listdir(fd) and not any(same_entry(fd, path.name, file) for path, _, file in staged):
            return
    recovered = take_back(parent, directory.name, parent, directory.parent, fd)
    if recovered is not None:
        remove_stage(parent, recovered, fd)


def private_pair_at(parent, name, directory, staged):
    # Staging and new output directories use the same two basenames.
    return (
        same_entry(parent, name, directory)
        and owned_with_mode(directory, 0o700)
        and len(os.listdir(directory)) == len(staged)
        and all(same_entry(directory, tmp.name, fd) and owned_with_mode(fd, 0o600) for _, tmp, fd in staged)
    )


def publish(parent, paths, data, *, new_directory, history_chain=()):
    directory = paths[0].parent
    base = directory.parent if new_directory else directory

    def check_parent():
        # samefile alone would accept a link back to a moved history folder.
        if (not all(same_entry(*edge) for edge in history_chain)
                or not base.exists() or not os.path.samefile(base, parent)):
            raise ValueError(f"output directory moved: {base}")

    check_parent()
    # Keep the stage and files open to prevent inode reuse.
    with ExitStack() as handles, ExitStack() as cleanup:
        stage, scratch = create_stage(handles, parent, base)
        staged = []
        for path, temporary in zip(paths, transcript_paths(scratch)):
            fd = os.open(temporary.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=stage)
            handles.callback(os.close, fd)
            cleanup.callback(retract, stage, temporary.name, stage, scratch, fd)
            staged.append((path, temporary, fd))
            with os.fdopen(fd, "w", encoding="utf-8", closefd=False) as stream:
                if path.suffix == ".json":
                    json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
                    stream.write("\n")
                elif data["text"]:
                    print(data["text"], file=stream)
        if not private_pair_at(parent, scratch.name, stage, staged):
            raise ValueError(f"staging directory changed: {scratch}")
        with ExitStack() as rollback:
            target = parent
            tip = "" if history_chain else "; choose --out NEW_DIR"
            if new_directory:
                # A rename would publish whatever replaced the staging name
                # after the last check. Claim an empty directory instead and
                # link only the two files from the pinned staging descriptor.
                target = create_private_directory(handles, parent, directory)
                rollback.callback(retract_directory, parent, directory, target, staged)
                check_parent()
            for path, temporary, fd in staged:
                if not same_entry(stage, temporary.name, fd) or not owned_with_mode(fd, 0o600):
                    raise ValueError(f"staging file changed during publication: {temporary}")
                os.link(temporary.name, path.name, src_dir_fd=stage, dst_dir_fd=target, follow_symlinks=False)
                rollback.callback(retract_output, target, path, stage, scratch, fd)
                if not same_entry(target, path.name, fd):
                    # Undo a link to the wrong source only while both names agree.
                    retract(target, path.name, stage, scratch, stage, source=temporary.name)
                    raise ValueError(f"output changed during publication: {path}{tip}")
            if new_directory and not private_pair_at(parent, scratch.name, stage, staged):
                raise ValueError(f"staging directory changed: {scratch}")
            # Drop the staging links while rollback still has the open directory.
            cleanup.close()
            check_parent()
            if new_directory:
                if not private_pair_at(parent, directory.name, target, staged):
                    raise ValueError(f"output changed during publication: {directory}{tip}")
            else:
                for path, _, fd in staged:
                    if not same_entry(target, path.name, fd) or not owned_with_mode(fd, 0o600):
                        raise ValueError(f"output changed during publication: {path}{tip}")
            rollback.pop_all()
    print(*paths, sep="\n", file=sys.stderr)


def history_child(handles, parent, name):
    try:
        return open_directory(handles, name, parent=parent)
    except FileNotFoundError:
        with suppress(FileExistsError):
            os.mkdir(name, mode=0o700, dir_fd=parent)
        # Even a successful mkdir does not prove what the name denotes.
        return open_directory(handles, name, parent=parent)


def archive(args, data):
    now = datetime.now(timezone.utc)
    # Resolve only ancestors above the selected root (e.g. /tmp on macOS).
    root = args.history_dir.absolute()
    root = Path(os.path.normpath(root.parent.resolve() / root.name))
    month = root / now.strftime("%Y") / now.strftime("%m")
    check_destination(args, month)
    base = root.parent
    while base != base.parent and not base.is_dir():
        base = base.parent
    with ExitStack() as handles:
        # Do not follow links inserted since we resolved the ancestor path.
        parent = open_directory(handles, base, flags=getattr(os, "O_NOFOLLOW_ANY", os.O_NOFOLLOW))
        chain = []
        for name in month.relative_to(base).parts:
            try:
                child = history_child(handles, parent, name)
            except OSError as error:
                if error.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise ValueError(f"refusing history symlink or non-directory: {name}") from None
                raise
            chain.append((parent, name, child))
            parent = child
        check_destination(args, month)
        # The random suffix needs no shared counter, machine name or source path.
        destination = month / f"{now:%Y%m%dT%H%M%S.%fZ}-{uuid4().hex}"
        publish(parent, transcript_paths(destination), data, new_directory=True, history_chain=chain)


def run(args):
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1"
    )
    sys.addaudithook(deny_network)
    directory = args.out or args.media.parent
    paths = transcript_paths(directory, "" if args.out else f"{args.media.stem}.")
    # Avoid expensive inference on a rerun. Publication still checks atomically.
    for path in [args.out] if args.out else paths:
        if os.path.lexists(path):
            raise FileExistsError(f"refusing to overwrite {path}; choose --out NEW_DIR")
    with ExitStack() as handles:
        # Inference can take an hour. Never reopen the destination by name.
        parent = open_directory(handles, directory.parent if args.out else directory)
        check_destination(args, directory)
        if args.out:
            pcm = decode(args.media, args.audio_stream)
        else:
            pcm = decode(args.media.name, args.audio_stream, dir_fd=parent)
        data = transcribe(args, pcm)
        check_destination(args, directory)
        try:
            publish(parent, paths, data, new_directory=bool(args.out))
        except FileExistsError as error:
            path = error.filename2 or error.filename
            raise FileExistsError(f"refusing to overwrite {path}; choose --out NEW_DIR") from None
    if args.history_dir:
        try:
            archive(args, data)
        except Exception as error:
            raise RuntimeError(f"history failed; local transcripts saved at the paths above: {error}") from None


def main():
    argv = sys.argv[1:]
    command = argv.pop(0) if argv and argv[0] in ("prepare", "run") else None
    parser = argparse.ArgumentParser(
        prog="transcribe-local" + (f" {command}" if command else ""),
        description={
            None: "transcribe-local FILE uses prepared Cohere full offline and detects the language. "
                  "It writes NAME.transcript.txt and NAME.transcript.json beside FILE.",
            "prepare": "Download and verify a pinned model (online).",
            "run": "Transcribe local audio or video offline with explicit directories.",
        }[command],
        epilog=None if command else "Other commands: transcribe-local prepare --help (online setup), "
                                    "transcribe-local run --help (explicit directories).",
    )
    parser.add_argument("--model", choices=MODELS, default="full", help="default: full")
    parser.add_argument("--model-dir", type=Path, required=bool(command),
                        help="snapshot directory" if command else "default: ~/.local/share/transcribe-local/MODEL")
    if command != "prepare":
        parser.add_argument("--whisper-dir", type=Path, help="allow one fallback to this prepared Whisper snapshot")
        parser.add_argument("--no-fallback", action="store_true", help="use only the requested model")
        parser.add_argument("--language", choices=LANGUAGES, default="auto", metavar="CODE", help="language code or auto")
        parser.add_argument("--mode", choices=("clean", "verbatim"), default="clean", help="Cohere style only")
        parser.add_argument("--out", type=Path, required=command == "run", help="write to a new directory instead")
        parser.add_argument("--history-dir", type=Path, metavar="DIR", help="also archive transcripts under DIR/YYYY/MM")
        parser.add_argument("--audio-stream", type=int, default=0, help="zero-based audio track (default: 0)")
        parser.add_argument("media", type=Path, metavar="FILE")
    args = parser.parse_args(argv)
    try:
        if command == "prepare":
            prepare(MODELS[args.model], args.model_dir)
        else:
            args.model_dir = args.model_dir or prepared(args.model)
            run(args)
    except Exception as error:
        parser.exit(1, f"transcribe-local: {type(error).__name__}: {error}\n")


if __name__ == "__main__":
    main()
