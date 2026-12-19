{
  buildEnv,
  deno,
  ffmpeg-headless,
  python3Packages,
  yt-dlp,
}:
# EJS belongs in yt-dlp's Python environment, not alongside its executables.
assert builtins.elem python3Packages.yt-dlp-ejs yt-dlp.dependencies;
buildEnv {
  name = "media-tools";
  paths = [
    ffmpeg-headless
    yt-dlp
    deno
  ];
  pathsToLink = [ "/bin" ];
  meta.mainProgram = "yt-dlp";
}
