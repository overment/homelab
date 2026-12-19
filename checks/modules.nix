{
  pkgs,
  nix-darwin,
  darwinModules,
}:
let
  # Separate evaluation fixtures, never an exported system or a canary import.
  fixture =
    settings:
    (nix-darwin.lib.darwinSystem {
      modules = [
        darwinModules.godot-host
        darwinModules.vscreen-host
        darwinModules.https-observer
        {
          nixpkgs.hostPlatform = "aarch64-darwin";
          system.stateVersion = 7;
          homelab = settings;
        }
      ];
    }).config;
  off = fixture { };
  on = fixture {
    godot.enable = true;
    vscreen = {
      enable = true;
      binary = "/example/vscreen";
    };
    httpsObserver.enable = true;
  };
  hasGodot =
    config: builtins.any (p: pkgs.lib.hasPrefix "godot-4.8-" p.name) config.environment.systemPackages;
in
assert
  !off.homelab.godot.enable && !off.homelab.vscreen.enable && !off.homelab.httpsObserver.enable;
assert !(hasGodot off) && hasGodot on;
assert !(off.launchd.user.agents ? "vscreen.display");
assert !(off.launchd.user.agents ? "https.observer");
assert
  on.launchd.user.agents."vscreen.display".serviceConfig.ProgramArguments == [
    "/example/vscreen"
    "display"
    "start"
  ];
assert on.launchd.user.agents."https.observer".serviceConfig.StartInterval == 60;
pkgs.runCommand "extras-tests" { } ''
  ${pkgs.nodejs_24}/bin/node --test ${../extras}/test.mjs
  touch "$out"
''
