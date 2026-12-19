{
  pkgs,
  lib,
  brand ? "Homelab",
  guard ? "",
}:
let
  palette = import ./palette.nix;
  theme = import ./rex.nix { inherit lib palette; };
  names = lib.attrNames palette;
  render =
    file:
    pkgs.writeText (baseNameOf file) (
      builtins.replaceStrings (map (name: "@${name}@") names) (map (name: palette.${name}) names) (
        builtins.readFile file
      )
    );
  # Only these commands go on the interactive PATH. No Node, Git or service PATH changes.
  tools = with pkgs; [
    starship
    fzf
    zoxide
    ripgrep
    fd
    eza
    bat
    delta
    lazygit
  ];
in
pkgs.runCommand "${lib.toLower brand}-terminal" { } ''
  mkdir -p "$out/bin" "$out/fonts"
  for tool in ${lib.escapeShellArgs (map lib.getBin tools)}; do
    ln -s "$tool"/bin/* "$out/bin/"
  done
  for face in Regular Italic Bold BoldItalic; do
    ln -s "${pkgs.jetbrains-mono}/share/fonts/truetype/JetBrainsMono-$face.ttf" "$out/fonts/"
  done
  cp ${pkgs.writeText "${brand}-Ink" theme} "$out/${brand}-Ink"
  cat ${pkgs.writeText "guard.zsh" guard} ${render ./init.zsh} > "$out/init.zsh"
  cp ${render ./starship.toml} "$out/starship.toml"
  cp ${render ./lazygit.yml} "$out/lazygit.yml"
  cp ${./activate} "$out/activate"
  chmod +x "$out/activate"

  # Generate once per Nix build, not three subprocesses on every new tab.
  HOME="$TMPDIR" "$out/bin/starship" init zsh --print-full-init > "$out/starship.zsh"
  "$out/bin/fzf" --zsh > "$out/fzf.zsh"
  "$out/bin/zoxide" init zsh > "$out/zoxide.zsh"
  ln -s ${pkgs.zsh-autosuggestions}/share/zsh-autosuggestions/zsh-autosuggestions.zsh "$out/autosuggestions.zsh"
  ln -s ${pkgs.zsh-syntax-highlighting}/share/zsh-syntax-highlighting "$out/highlighting"
''
