{
  config,
  lib,
  ...
}:
let
  cfg = config.homelab.secrets;
  inherit (config.homelab) user;
  readByTheUserOnly = secret: {
    inherit (secret) file path;
    owner = user;
    group = "staff";
    mode = "600";
    symlink = false;
  };
in
{
  options.homelab.secrets = lib.mkOption {
    type = lib.types.attrsOf (
      lib.types.submodule {
        options = {
          file = lib.mkOption {
            type = lib.types.path;
            description = "The encrypted file in secrets/.";
          };
          path = lib.mkOption {
            type = lib.types.str;
            description = "Where this host keeps the decrypted file.";
          };
        };
      }
    );
    default = { };
    description = ''
      Secrets that this host decrypts with its SSH host key when it boots
      and at each activation. Each one is a file that only the user reads.
      The decrypted value is never in the Nix store.
    '';
  };

  config.age.secrets = lib.mapAttrs (_: readByTheUserOnly) cfg;
}
