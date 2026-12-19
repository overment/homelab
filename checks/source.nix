{
  pkgs,
  source,
  encryptedFiles ? false,
}:
pkgs.runCommand "source-is-clean"
  {
    nativeBuildInputs = [
      pkgs.nixfmt
      pkgs.statix
      pkgs.deadnix
      pkgs.gnugrep
      pkgs.findutils
    ];
  }
  ''
    cd ${source}
    find . -name '*.nix' -print0 | xargs -0 nixfmt --check
    statix check .
    deadnix --fail .
    pattern='sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----'
    # Silence matches, including filenames. Only grep's no-match exit is safe.
    status=0
    grep -raE ${pkgs.lib.optionalString encryptedFiles "--exclude='*.age'"} -e "$pattern" . >/dev/null 2>&1 || status=$?
    if [ "$status" != 1 ]; then
      echo 'Possible key or unreadable source. Inspect privately.' >&2
      exit 1
    fi
    touch "$out"
  ''
