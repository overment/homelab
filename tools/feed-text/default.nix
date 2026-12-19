{
  makeWrapper,
  python313,
  runCommand,
}:
runCommand "feed-text"
  {
    nativeBuildInputs = [ makeWrapper ];
    meta.mainProgram = "feed-text";
  }
  ''
    app="$out/libexec/feed-text"
    mkdir -p "$out/bin" "$app"
    cp ${./cli.py} "$app/__main__.py"
    cp ${./extract.py} "$app/extract.py"
    ln -s ${python313.pkgs.lxml}/${python313.sitePackages}/lxml "$app/lxml"
    makeWrapper ${python313}/bin/python3 "$out/bin/feed-text" \
      --add-flags "-I -S -B $app"
    "$out/bin/feed-text" --check
  ''
