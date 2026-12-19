{
  ffmpeg-headless,
  lib,
  makeWrapper,
  python313,
  runCommand,
}:
runCommand "video-frames"
  {
    nativeBuildInputs = [ makeWrapper ];
    meta.mainProgram = "video-frames";
  }
  ''
    mkdir -p "$out/bin"
    makeWrapper ${python313}/bin/python3 "$out/bin/video-frames" \
      --set PATH ${lib.makeBinPath [ ffmpeg-headless ]} \
      --add-flags "-I -S -B ${./video_frames.py}"
    "$out/bin/video-frames" --help >/dev/null
  ''
