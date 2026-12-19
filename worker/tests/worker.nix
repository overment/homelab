worker:
let
  inherit (worker.config) homelab launchd age;
  copy = builtins.fromJSON (builtins.readFile homelab.limen.configuration);
  watch = launchd.user.agents."limen.watch".serviceConfig;
  app = "${homelab.home}/.local/share/limen/app";
in
assert homelab.user == "admin";
assert age.secrets == { };
assert copy.machine == "canary" && copy.repositories == [ "example-org/worker-trial" ];
assert copy.limits.mostRunsAtOneTime == 1;
assert copy.runsFolder == homelab.limen.runsFolder;
assert copy.readOnlyFolders == [ "/nix/store" ];
assert homelab.folders."${homelab.home}/.config/limen/keys" == "700";
assert builtins.attrNames launchd.user.agents == [ "limen.watch" ];
assert watch.Label == "limen.watch" && watch.RunAtLoad && !watch.KeepAlive.SuccessfulExit;
assert watch.WorkingDirectory == app;
assert watch.EnvironmentVariables.PATH == builtins.concatStringsSep ":" homelab.limen.path;
assert builtins.elem "/nix/var/nix/profiles/system/sw/bin/node" watch.ProgramArguments;
assert builtins.elem "${app}/bin/worker.ts" watch.ProgramArguments;
assert builtins.elem "watch" watch.ProgramArguments;
worker.system
