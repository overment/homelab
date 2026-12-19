"""Pinned Hugging Face snapshots. No cache, model-supplied manifest or Hub client."""

import hashlib
import shutil
import ssl
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.request import urlopen


@dataclass(frozen=True)
class Model:
    repo: str
    revision: str
    weights: str
    config: str
    index: Optional[str] = None

    @property
    def files(self):
        # Whisper has no index and ships its tokenizer in the wheel.
        if self.index is None:
            return {"config.json": self.config, "weights.safetensors": self.weights}
        return {
            "config.json": self.config,
            "model.safetensors.index.json": self.index,
            "model.safetensors": self.weights,
            "alignment_tokenizer/tokenizer.json": "f8cc0473d6eddf38289a2084c3a12bbf211911ff95819fe5f3ee43c113bb1587",
            "alignment_tokenizer/tokenizer_config.json": "0c661b8af99274bf302673793b8e85ae90050d330a8be42cf121f61c64c75f68",
            "chat_template.jinja": "54a355aeca36937a3152140f93316847497717c68bdcbd534ec0db154812746c",
            "generation_config.json": "66f1c7bee7c16a0ec29b660a9c178693aa3aebc527b5b49491eae5485f947bf4",
            "processor_config.json": "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773",
            "special_tokens_map.json": "d385b32b139031cd70ae6d5010b6ad47803e4e5e672418a8e2a10353eddb09bf",
            "tokenizer.json": "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5",
            "tokenizer_config.json": "9acb489676f6933e83f121cb0974d1f055b283dca5b7bf7c99cc647c7942abc3",
        }


MODELS = {
    "full": Model(
        repo="mlx-community/cohere-transcribe-2.0-8bit",
        revision="062c60e1cbad7fdb2591235b569fb8ba6b709f8b",
        weights="e9b0b6e871d69f3a79567a335775d1db33cf88c5cfec6f90f2f0f2bdb43f8571",
        index="6b7e26740d5bca27189ccf01dd7ad9b51a1c31cc1c73ec9cc83ce7befde6cf13",
        config="9f549dacb6e740d85d5ff8900cd0fc68d8388a8265a18f78f19a1a20018370ed",
    ),
    "nano": Model(
        repo="mlx-community/cohere-transcribe-2.0-nano-8bit",
        revision="a672c2ff33b580749bd81473b4526a1a0b021e9f",
        weights="f2f6c7d47702ff49b4b17d94f1876d92e136d6abfd74cc2364ddf0769764790f",
        index="dec1badb7abe7cf7402daba85a426daafcfda7ca8c437b697013c9235f35dc74",
        config="1d19bb6e8606415cc7471971fc8dd9fb06793167c2205a926584f1e98a73bc59",
    ),
    "whisper": Model(
        repo="mlx-community/whisper-large-v3-turbo",
        revision="a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
        weights="951ed3fc1203e6a62467abb2144a96ce7eafca8fa77e3704fdb8635ff3e7f8a6",
        config="b34fc29e4e11e0a25e812775dd67f4dd16fc2c8eb43d28ae25ff7d660ecb6379",
    ),
}


def verify(model: Model, directory: Path):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"expected a prepared model directory: {directory}")
    files = model.files
    if not {"model.safetensors", "weights.safetensors"}.intersection(files):
        raise ValueError("incomplete model inventory")
    # MLX globs model*.safetensors, so checking only the expected files is unsafe.
    allowed = set(files) | {name.split("/")[0] for name in files}
    for path in directory.rglob("*"):
        name = path.relative_to(directory).as_posix()
        if path.is_symlink() or name not in allowed:
            raise ValueError(f"unexpected model entry: {name}")
    for name, expected in files.items():
        path = directory / name
        if not path.is_file():
            raise ValueError(f"missing model file: {name}")
        digest = hashlib.sha256()
        with path.open("rb") as source:
            while block := source.read(1024 * 1024):
                digest.update(block)
        if digest.hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch: {name}")


def download(url, target):
    import certifi

    context = ssl.create_default_context(cafile=certifi.where())
    with urlopen(url, timeout=120, context=context) as response, target.open("xb") as out:
        shutil.copyfileobj(response, out, length=1024 * 1024)


def prepare(model: Model, directory: Path):
    directory.mkdir(mode=0o700)
    try:
        base = f"https://huggingface.co/{model.repo}/resolve/{model.revision}"
        for name in model.files:
            path = directory / name
            path.parent.mkdir(exist_ok=True)
            download(f"{base}/{name}", path)
        verify(model, directory)
    except BaseException:
        shutil.rmtree(directory)
        raise
