{
  config,
  lib,
  ...
}:
let
  cfg = config.homelab.vscreen;
in
{
  options.homelab.vscreen = {
    enable = lib.mkEnableOption "a virtual display at login";
    binary = lib.mkOption {
      type = lib.types.strMatching "/.+";
      description = ''
        The vscreen binary. A Swift build by hand installs it
        (scripts/install.sh in the vscreen checkout). This flake declares
        only the service that starts the hidden display at login.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    launchd.user.agents."vscreen.display".serviceConfig = {
      Label = "vscreen.display";
      ProgramArguments = [
        cfg.binary
        "display"
        "start"
      ];
      WorkingDirectory = "/";
      RunAtLoad = true;
    };
  };
}
