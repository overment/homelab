{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.homelab;
  nixDarwinManagesNix = cfg.nixInstaller == "upstream";
  asTheUser = "sudo --user=${lib.escapeShellArg cfg.user} --";
  folderWithMode = folder: mode: ''
    ${asTheUser} /bin/mkdir -p ${lib.escapeShellArg folder}
    ${asTheUser} /bin/chmod ${mode} ${lib.escapeShellArg folder}
  '';
  modeIs = mode: path: ''test "$(/usr/bin/stat -f %Lp ${lib.escapeShellArg path})" = ${mode}'';
  theFolderHasItsMode =
    folder: mode: lib.nameValuePair "the folder ${folder} has the mode ${mode}" (modeIs mode folder);
  theServiceIsLoaded =
    _: agent:
    lib.nameValuePair "the service ${agent.serviceConfig.Label} is loaded in the login session of ${cfg.user}" ''/bin/launchctl print "gui/$(/usr/bin/id -u ${lib.escapeShellArg cfg.user})/${agent.serviceConfig.Label}"'';
  holds = fact: command: ''
    holds ${lib.escapeShellArg fact} ${lib.escapeShellArg command}
  '';
  hostCheck = pkgs.writeShellScriptBin "homelab-check" ''
    failures=0
    holds() {
      if /bin/sh -c "$2" >/dev/null 2>&1; then
        echo "ok    $1"
      else
        echo "FAIL  $1"
        failures=$((failures + 1))
      fi
    }
    ${lib.concatStrings (lib.mapAttrsToList holds cfg.checks)}
    ${lib.removeSuffix "\n" cfg.extraCheckScript}
    echo "$failures facts do not hold."
    [ "$failures" -eq 0 ]
  '';
in
{
  options.homelab = {
    user = lib.mkOption {
      type = lib.types.str;
      description = "The login user that owns the lab services on this host.";
    };

    home = lib.mkOption {
      type = lib.types.str;
      default = lib.concatStringsSep "/" [
        "/Users"
        cfg.user
      ];
      description = "The home folder of that user.";
    };

    nixInstaller = lib.mkOption {
      type = lib.types.enum [
        "determinate"
        "upstream"
      ];
      default = "determinate";
      description = ''
        What installed Nix on this host. With "determinate" the Determinate
        daemon owns Nix and nix-darwin leaves it alone, so no nix.* option
        has an effect. With "upstream" nix-darwin owns Nix.
      '';
    };

    alwaysOn = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Whether this Mac never sleeps. For a desktop Mac that serves the
        lab with no person at it: a Mac that sleeps ends its live runs. Its
        display still sleeps, and its screen still locks.
      '';
    };

    sshFromTheTailnetOnly = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Whether Remote Login takes only the user of the lab, only with a
        key, and only from an address of Tailscale. It writes
        /etc/ssh/sshd_config.d/00-homelab.conf. On a Mac where a person
        made that file by hand, move the file away before the first
        rebuild with this option: nix-darwin does not replace a file that
        it did not write.
      '';
    };

    managedShell = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = ''
        Whether nix-darwin owns /etc/zshenv, /etc/zshrc, /etc/zprofile and
        /etc/bashrc, which puts the declared packages on the PATH of every
        shell. Off on a Mac with years of shell setup made by hand: there
        the packages stay reachable in /run/current-system/sw/bin only.
      '';
    };

    node = lib.mkOption {
      type = lib.types.package;
      default = pkgs.nodejs_24;
      description = ''
        The Node of this host. The loop of Limen runs it by the path of the
        system profile, /nix/var/nix/profiles/system/sw/bin/node, so a new
        version does not change the service file and a rebuild does not
        start the loop again.
      '';
    };

    folders = lib.mkOption {
      type = lib.types.attrsOf (lib.types.strMatching "[0-7]{3}");
      default = { };
      description = ''
        Folders of the user that must exist, each with its mode. The
        activation makes a missing folder and sets the mode. It never
        touches what a folder holds.
      '';
    };

    checks = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = { };
      description = ''
        Facts that must hold on the running host: a sentence, and the shell
        command that is true when the sentence is. The command
        homelab-check runs each one without printing its output.
      '';
    };

    extraCheckScript = lib.mkOption {
      type = lib.types.lines;
      default = "";
      description = "Additional host checks; increment failures for each failed check.";
    };

    extraPackages = lib.mkOption {
      type = lib.types.listOf lib.types.package;
      default = [ ];
      description = "Additional tools for this host.";
    };
  };

  config = {
    nixpkgs.hostPlatform = "aarch64-darwin";

    system = {
      stateVersion = 7;
      primaryUser = cfg.user;
      activationScripts.postActivation.text = lib.concatStrings (
        lib.mapAttrsToList folderWithMode cfg.folders
      );
    };

    users.users.${cfg.user}.home = cfg.home;

    nix = {
      enable = nixDarwinManagesNix;
      settings = lib.mkIf nixDarwinManagesNix {
        experimental-features = [
          "nix-command"
          "flakes"
        ];
      };
    };

    programs = {
      zsh.enable = cfg.managedShell;
      bash.enable = cfg.managedShell;
    };

    environment.systemPackages = [
      pkgs.git
      pkgs.gh
      pkgs.ripgrep
      cfg.node
    ]
    ++ cfg.extraPackages
    ++ [ hostCheck ];

    power = lib.mkIf cfg.alwaysOn {
      sleep = {
        computer = "never";
        display = 10;
      };
    };

    environment.etc."ssh/sshd_config.d/00-homelab.conf" = lib.mkIf cfg.sshFromTheTailnetOnly {
      text = ''
        PasswordAuthentication no
        KbdInteractiveAuthentication no
        PermitRootLogin no
        PubkeyAuthentication yes
        AuthenticationMethods publickey
        AllowUsers ${cfg.user}@100.64.0.0/10 ${cfg.user}@fd7a:115c:a1e0::/48
      '';
    };

    homelab.checks =
      lib.mapAttrs' theFolderHasItsMode cfg.folders
      // lib.mapAttrs' theServiceIsLoaded config.launchd.user.agents
      // lib.optionalAttrs cfg.alwaysOn {
        "this Mac never sleeps" = ''/usr/bin/pmset -g | /usr/bin/grep -Eq "^ *sleep +0( |$)"'';
      }
      // lib.optionalAttrs cfg.sshFromTheTailnetOnly {
        "Remote Login takes a key from the tailnet only" =
          ''/usr/bin/grep -q "^AllowUsers ${cfg.user}@100.64.0.0/10" /etc/ssh/sshd_config.d/00-homelab.conf'';
      };
  };
}
