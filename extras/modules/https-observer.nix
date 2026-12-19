{
  config,
  lib,
  pkgs,
  ...
}:
{
  options.homelab.httpsObserver.enable = lib.mkEnableOption "an HTTPS health check at login";

  config = lib.mkIf config.homelab.httpsObserver.enable {
    launchd.user.agents."https.observer".serviceConfig = {
      Label = "https.observer";
      ProgramArguments = [
        "/usr/bin/env"
        "-i"
        "${pkgs.nodejs_24}/bin/node"
        "${../https-observer}/observer.cjs"
        "check"
      ];
      StartInterval = 60;
    };
  };
}
