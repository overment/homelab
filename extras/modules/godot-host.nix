{
  config,
  lib,
  pkgs,
  ...
}:
{
  options.homelab.godot.enable = lib.mkEnableOption "pinned Godot 4.8 for Apple Silicon";
  config = lib.mkIf config.homelab.godot.enable {
    environment.systemPackages = [ (import ./godot.nix { inherit pkgs; }).godot ];
  };
}
