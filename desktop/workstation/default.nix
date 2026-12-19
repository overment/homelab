{
  pkgs,
  helium,
  brand ? "Homelab",
}:
let
  palette = import ../terminal/palette.nix;
  scheme = import ./sublime.nix {
    inherit palette;
    name = "${brand} Ink";
  };
  ink = pkgs.writeText "${brand}-Ink.sublime-color-scheme" (builtins.toJSON scheme);
  # Adaptive normally adds 15% white to dark editor backgrounds in the sidebar and tab strip.
  ui = pkgs.writeText "${brand}-Ink.sublime-theme" (
    builtins.toJSON {
      extends = "Adaptive.sublime-theme";
      variables = {
        dark_bg = palette.chrome;
        medium_dark_bg = palette.chrome;
        tabset_dark_bg = palette.chrome;
        tabset_medium_dark_bg = palette.chrome;
        tabset_dark_tint_mod = "color(black a(0.25))";
      };
      rules = [
        {
          class = "sidebar_label";
          fg = palette.secondary;
        }
        {
          class = "tree_row";
          attributes = [ "selected" ];
          "layer0.tint" = "#292531";
          "layer0.opacity" = 1.0;
        }
        {
          class = "status_bar";
          "layer0.tint" = palette.chrome;
        }
      ];
    }
  );
in
pkgs.writeShellScriptBin "workstation" ''
  exec ${pkgs.python3}/bin/python3 ${./.}/apply.py ${helium} ${ink} ${ui} "$@"
''
