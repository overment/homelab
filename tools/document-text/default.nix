{
  dejavu_fonts,
  fetchurl,
  linkFarm,
  makeWrapper,
  python313,
  runCommand,
}:
let
  wheel = src: {
    name = builtins.baseNameOf src.url;
    path = fetchurl src;
  };
  wheels = linkFarm "document-text-wheels" [
    (wheel {
      url = "https://files.pythonhosted.org/packages/e7/bb/bf88a781a53c905022b25b2d1fb742c908f86b8076403471f626cc41a508/pypdfium2-5.15.2-py3-none-macosx_13_0_arm64.whl";
      sha256 = "e71fe832e94421ac3c28d6a6ed4a9e61f22417089652d339f391c4ffc2a44c35";
    })
    (wheel {
      url = "https://files.pythonhosted.org/packages/07/ca/2108ae8a173048080bf0e282d72c94faa58e81466320757b3988b1272981/tesserocr-2.13.0-cp313-cp313-macosx_15_0_arm64.whl";
      sha256 = "99ab3cca8197b15a5bea31bd1bcabf60577f7ec5252c20b0a7eb7ffbcd72a1c3";
    })
  ];
  tessdata = name: sha256: {
    inherit name;
    path = fetchurl {
      url = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/65727574dfcd264acbb0c3e07860e4e9e9b22185/${name}";
      inherit sha256;
    };
  };
  languages = linkFarm "document-text-tessdata" [
    (tessdata "eng.traineddata" "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2")
    (tessdata "pol.traineddata" "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2")
    (tessdata "LICENSE" "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30")
  ];
  fixturePython = python313.withPackages (ps: [ ps.pillow ]);
in
runCommand "document-text"
  {
    nativeBuildInputs = [
      makeWrapper
      python313.pkgs.pip
    ];
    meta.mainProgram = "document-text";
  }
  ''
    app="$out/libexec/document-text"
    mkdir -p "$out/bin" "$app/engine"
    pip --isolated install --no-index --no-cache-dir --no-compile --no-deps \
      --platform macosx_15_0_arm64 --only-binary=:all: --target "$app/engine" ${wheels}/*.whl
    rm -rf "$app/engine/bin"
    ln -s ${languages} "$app/engine/tessdata"
    cp ${./engine.py} "$app/engine/__main__.py"
    cp ${./document_text.py} "$app/document_text.py"
    ${fixturePython}/bin/python3 ${./fixtures.py} "$app" ${dejavu_fonts.minimal}/share/fonts/truetype/DejaVuSans.ttf
    makeWrapper ${python313}/bin/python3 "$out/bin/document-text" \
      --add-flags "-I -S -B $app/document_text.py"
    "$out/bin/document-text" --check
  ''
