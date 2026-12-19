{
  pkgs,
  terminal,
  installer ? "setup.py",
}:
let
  dmg = pkgs.fetchurl {
    url = "https://blob.superlogical.com/public/rex-app/stable/Rex-1.0.0-2275.dmg";
    hash = "sha256-bDkZ7sG1zKglqY/LvMSTadlmOuCRzz7IHbShTUCkbb0=";
  };
in
pkgs.writeShellScriptBin "rex-setup" ''
  exec ${pkgs.python3}/bin/python3 ${./.}/${installer} ${dmg} ${terminal} ${./init.lua} "$@"
''
