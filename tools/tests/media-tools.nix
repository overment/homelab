{ pkgs, media-tools }:
let
  inherit (pkgs.python3) interpreter sitePackages;
in
pkgs.runCommand "media-tools-offline" { } ''
  env -i HOME="$PWD" TMPDIR="$PWD" PATH=${media-tools}/bin \
    DENO_DIR="$PWD/deno" DENO_NO_UPDATE_CHECK=1 \
    ${interpreter} -I ${./media-tools.py} ${./media.info.json} \
      ${pkgs.yt-dlp}/${sitePackages} ${pkgs.python3Packages.yt-dlp-ejs}/${sitePackages}
  touch "$out"
''
