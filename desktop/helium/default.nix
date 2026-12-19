{
  pkgs,
  lib,
  themeName ? "Homelab Ink",
  tabName ? "Homelab New Tab",
  shortcuts ? { },
  catalog ? "",
}:
let
  ink = import ../terminal/palette.nix;
  rgb =
    hex:
    map (i: lib.fromHexString (builtins.substring i 2 hex)) [
      1
      3
      5
    ];
  theme = {
    manifest_version = 3;
    name = themeName;
    version = "1.0.0";
    description = "Warm graphite, ivory labels and muted lavender controls.";
    theme.colors = lib.mapAttrs (_: rgb) {
      frame = ink.ink;
      frame_inactive = ink.ink;
      toolbar = ink.surface;
      toolbar_button_icon = ink.secondary;
      background_tab = ink.ink;
      tab_text = ink.text;
      tab_background_text = ink.secondary;
      bookmark_text = ink.secondary;
      omnibox_background = ink.ink;
      omnibox_text = ink.text;
      ntp_background = ink.ink;
      ntp_text = ink.text;
      ntp_link = ink.lavender;
      button_background = ink.selection;
    };
  };
  tab = {
    manifest_version = 3;
    name = tabName;
    version = "1.0.0";
    description = "A quiet landscape and local shortcuts. Press / to find a destination.";
    chrome_url_overrides.newtab = "index.html";
  };
  variables = lib.concatStringsSep "\n" (lib.mapAttrsToList (k: v: "  --${k}: ${v};") ink);
in
pkgs.runCommand "homelab-helium" { } ''
  mkdir -p "$out/Ink" "$out/New Tab"
  cp ${pkgs.writeText "ink.json" (builtins.toJSON theme)} "$out/Ink/manifest.json"
  cd "$out/New Tab"
  cp ${pkgs.writeText "tab.json" (builtins.toJSON tab)} manifest.json
  cp ${
    pkgs.writeText "index.html" (
      lib.replaceStrings (lib.attrNames shortcuts) (lib.attrValues shortcuts) (
        builtins.readFile ./index.html
      )
    )
  } index.html
  cp ${pkgs.writeText "launcher.js" (catalog + builtins.readFile ./launcher.js)} launcher.js
  cp ${
    pkgs.writeText "style.css" (
      builtins.replaceStrings [ "@palette@" ] [ variables ] (builtins.readFile ./style.css)
    )
  } style.css
  ${pkgs.python3}/bin/python3 ${./landscape.py} > landscape.svg
''
