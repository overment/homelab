{
  lib,
  fetchurl,
  ffmpeg-headless,
  linkFarm,
  makeWrapper,
  python313,
  runCommand,
}:
let
  # Each requirement is a direct wheel URL with a mandatory SHA-256 fragment.
  lock = lib.splitString "\n" (lib.trim (builtins.readFile ./wheels.txt));
  wheel =
    line:
    let
      parts = lib.splitString "#sha256=" line;
      url = builtins.head parts;
      sha256 = builtins.elemAt parts 1;
    in
    {
      name = builtins.baseNameOf url;
      path = fetchurl { inherit url sha256; };
    };
  wheels = linkFarm "transcribe-local-wheels" (map wheel lock);
in
runCommand "transcribe-local"
  {
    nativeBuildInputs = [
      makeWrapper
      python313.pkgs.pip
    ];
    meta.mainProgram = "transcribe-local";
  }
  ''
    app="$out/libexec/transcribe-local"
    mkdir -p "$out/bin" "$app"
    pip --isolated install --no-index --no-cache-dir --no-compile --no-deps \
      --platform macosx_14_0_arm64 --only-binary=:all: --target "$app" ${wheels}/*.whl
    rm -rf "$app/bin"
    cp ${./local_media.py} "$app/local_media.py"
    cp ${./models.py} "$app/models.py"
    cp ${./transcribe_local.py} "$app/__main__.py"
    makeWrapper ${python313}/bin/python3 "$out/bin/transcribe-local" \
      --prefix PATH : ${lib.makeBinPath [ ffmpeg-headless ]} \
      --add-flags "-I -S $app"
    "$out/bin/transcribe-local" run --help >/dev/null
  ''
