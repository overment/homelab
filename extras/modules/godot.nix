{
  pkgs,
  name ? "godot-4.8-stable-6b1d9928d",
}:
let
  archive = pkgs.fetchurl {
    url = "https://github.com/godotengine/godot/releases/download/4.8-stable/Godot_v4.8-stable_macos.arm64.zip";
    hash = "sha256-3+7YZzvAeVZy/Ylc7H7AsKf+ERhbG/91z+mIOvbxhoo=";
  };
  # SHA-256 of Contents/MacOS/Godot in the release verified against SHA512-SUMS.txt.
  digest = "c10b61184966c27232258c8d9a803a73d1baa311c246a1b31c540393f822c64b";
  godot = pkgs.runCommand name { } ''
    mkdir -p "$out/bin"
    ${pkgs.unzip}/bin/unzip -q ${archive} -d "$out/libexec"
    ln -s "$out/libexec/Godot.app/Contents/MacOS/Godot" "$out/bin/godot"
    test -x "$out/bin/godot"
    echo "${digest}  $out/bin/godot" | sha256sum -c -
  '';
in
{
  inherit godot digest;
}
