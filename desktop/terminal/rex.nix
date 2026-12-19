{ lib, palette }:
let
  ansi = with palette; [
    surface
    coral
    mint
    gold
    blue
    lavender
    cyan
    text
    muted
    "#FFAAAC"
    "#BEE1C1"
    "#F7D2A6"
    "#C2CEEB"
    "#D3BCFF"
    "#B7DFDE"
    white
  ];
in
# Rex's Import Theme action reads the Ghostty theme format, not a full profile.
with palette;
''
  background = ${ink}
  foreground = ${text}
  cursor-color = ${cursor}
  cursor-text = ${ink}
  selection-background = ${selection}
  selection-foreground = ${white}
  ${lib.concatStringsSep "\n" (lib.imap0 (i: c: "palette = ${toString i}=${c}") ansi)}
''
