{ config, lib, ... }:
let
  inherit (config.homelab) home;
in
{
  imports = [
    ../modules/common.nix
    ../modules/secrets.nix
    ../modules/limen-host.nix
  ];

  homelab = {
    user = "admin";

    limen = {
      entrypoint = lib.mkDefault "bin/worker.ts";
      configuration = ./canary.limen.json;
      inherit (builtins.fromJSON (builtins.readFile ./canary.limen.json)) runsFolder;
      path = [
        "/run/current-system/sw/bin"
        "${home}/.npm-global/bin"
        "${home}/.local/bin"
        "/usr/bin"
        "/bin"
        "/usr/sbin"
        "/sbin"
      ];
    };
  };
}
