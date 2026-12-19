{
  config,
  lib,
  ...
}:
let
  cfg = config.homelab.limen;
  inherit (config.homelab) home;
  data = "${home}/.local/share/limen";
  app = "${data}/app";
  log = "${data}/watch.log";
  settings = "${home}/.config/limen";
  node = "/nix/var/nix/profiles/system/sw/bin/node";
  loopPath = lib.concatStringsSep ":" cfg.path;
  theLoopFinds =
    command:
    lib.nameValuePair "the loop finds ${command} on its PATH" "PATH=${lib.escapeShellArg loopPath} command -v ${command}";
in
{
  options.homelab.limen = {
    path = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      example = [
        "/run/current-system/sw/bin"
        "/usr/bin"
        "/bin"
      ];
      description = ''
        The folders where the loop and its runs find commands, in order.
        Limen gives a run each folder of this list that is outside the home
        folder, and each folder that its readOnlyFolders holds. A folder of
        /nix or /run/current-system is of use to a run only when
        readOnlyFolders names /nix/store.
      '';
    };

    entrypoint = lib.mkOption {
      type = lib.types.str;
      description = "Node entry point relative to the installed Limen app directory.";
    };

    watchShell = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [
        "/bin/sh"
        "-c"
        ''until [ -x "$0" ]; do /bin/sleep 1; done; exec "$0" "$@"''
      ];
      description = "Launch prefix for the watch; wait for the system Node at startup.";
    };

    nodeOptions = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [ ];
      description = "Additional Node arguments for the watch only.";
    };

    runsFolder = lib.mkOption {
      type = lib.types.str;
      description = "The existing folder of the runs, as the configuration of Limen names it.";
    };

    configuration = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      example = lib.literalExpression "./canary.limen.json";
      description = ''
        Optional non-secret copy of ~/.config/limen/config.json. It enters
        the Nix store. homelab-check compares the live file with this
        generation's copy. A rebuild never writes the live file.
      '';
    };
  };

  config = {
    launchd.user.agents."limen.watch".serviceConfig = {
      Label = "limen.watch";
      ProgramArguments =
        cfg.watchShell
        ++ [
          node
          "--disable-warning=ExperimentalWarning"
        ]
        ++ cfg.nodeOptions
        ++ [
          "${app}/${cfg.entrypoint}"
          "watch"
        ];
      EnvironmentVariables.PATH = loopPath;
      WorkingDirectory = app;
      StandardOutPath = log;
      StandardErrorPath = log;
      RunAtLoad = true;
      KeepAlive.SuccessfulExit = false;
      ThrottleInterval = 30;
    };

    homelab.folders = {
      ${data} = "700";
      ${settings} = "700";
      "${settings}/keys" = "700";
    };

    homelab.checks = {
      "Limen is installed at ${app}" = "test -f ${lib.escapeShellArg "${app}/${cfg.entrypoint}"}";
      "the configuration of Limen is there and only the user reads it" =
        ''test "$(/usr/bin/stat -f %Lp ${lib.escapeShellArg "${settings}/config.json"})" = 600'';
      "the keys of the two GitHub Apps are files that only the user reads" =
        ''test "$(/usr/bin/find ${lib.escapeShellArg "${settings}/keys"} -type f -name '*.key' -perm 600 | /usr/bin/wc -l)" -ge 2 && test -z "$(/usr/bin/find ${lib.escapeShellArg "${settings}/keys"} -type f ! -perm 600)"'';
      "the folder of the runs ${cfg.runsFolder} is there" =
        "test -d ${lib.escapeShellArg cfg.runsFolder}";
      "the loop runs the Node of this generation (if not: start the loop again when no run lives)" =
        ''pid=$(/bin/launchctl print "gui/$(/usr/bin/id -u)/limen.watch" | /usr/bin/awk '/^\tpid = /{print $3}') && test "$(/usr/sbin/lsof -a -p "$pid" -d txt -Fn | /usr/bin/sed -n 's/^n//p' | /usr/bin/head -n 1)" = "$(/usr/bin/readlink -f ${node})"'';
      "the loop runs" =
        ''/bin/launchctl print "gui/$(/usr/bin/id -u)/limen.watch" | /usr/bin/grep -q "state = running"'';
    }
    // lib.listToAttrs (
      map theLoopFinds [
        "node"
        "git"
        "gh"
        "pi"
      ]
    )
    // lib.optionalAttrs (cfg.configuration != null) {
      "the configuration of Limen is the copy that this repository holds (if not: bring one to the other)" =
        "/usr/bin/cmp -s ${cfg.configuration} ${lib.escapeShellArg "${settings}/config.json"}";
    };
  };
}
