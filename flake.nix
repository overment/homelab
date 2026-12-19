{
  description = "One macOS home worker, standalone tools, desktop setups and opt-in host modules";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    nix-darwin = {
      url = "github:nix-darwin/nix-darwin/master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    agenix = {
      url = "github:ryantm/agenix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      nix-darwin,
      agenix,
      ...
    }:
    let
      system = "aarch64-darwin";
      pkgs = nixpkgs.legacyPackages.${system};
      client =
        name: runtimeInputs:
        pkgs.writeShellScriptBin name ''
          unset NODE_OPTIONS NODE_PATH NODE_DEBUG NODE_DEBUG_NATIVE NODE_EXTRA_CA_CERTS NODE_USE_ENV_PROXY
          unset NODE_TLS_REJECT_UNAUTHORIZED HTTP_PROXY HTTPS_PROXY ALL_PROXY
          export PATH=${pkgs.lib.makeBinPath runtimeInputs}
          exec ${pkgs.nodejs_24}/bin/node --use-bundled-ca ${./tools}/${name}/${name}.mjs "$@"
        '';
      tools = {
        transcribe-local = pkgs.callPackage ./tools/transcribe-local { };
        transcribe = client "transcribe" [ pkgs.ffmpeg-headless ];
        brave-search = client "brave-search" [ ];
        firecrawl-local = client "firecrawl-local" [ ];
        media-tools = pkgs.callPackage ./tools/media-tools { };
        video-frames = pkgs.callPackage ./tools/video-frames { };
        feed-text = pkgs.callPackage ./tools/feed-text { };
        document-text = pkgs.callPackage ./tools/document-text { };
      };
      desktop = rec {
        terminal = pkgs.callPackage ./desktop/terminal { };
        helium = pkgs.callPackage ./desktop/helium { };
        rex = pkgs.callPackage ./desktop/rex { inherit terminal; };
        workstation = pkgs.callPackage ./desktop/workstation { inherit helium; };
      };
      canary = nix-darwin.lib.darwinSystem {
        modules = [
          agenix.darwinModules.default
          ./worker/hosts/canary.nix
        ];
      };
    in
    {
      darwinModules = {
        godot-host = ./extras/modules/godot-host.nix;
        vscreen-host = ./extras/modules/vscreen-host.nix;
        https-observer = ./extras/modules/https-observer.nix;
        common = ./worker/modules/common.nix;
        secrets = {
          imports = [
            agenix.darwinModules.default
            ./worker/modules/secrets.nix
          ];
        };
        limen-host = ./worker/modules/limen-host.nix;
      };
      darwinConfigurations = { inherit canary; };
      packages.${system} = tools // desktop;
      checks.${system} = {
        worker = import ./worker/tests/worker.nix canary;
        source = import ./checks/source.nix {
          inherit pkgs;
          source = self;
        };
        extras = import ./checks/modules.nix {
          inherit pkgs nix-darwin;
          inherit (self) darwinModules;
        };
        transcribe-local = pkgs.runCommand "transcribe-local-tests" { } ''
          export PATH=${pkgs.lib.makeBinPath [ pkgs.ffmpeg-headless ]}:$PATH
          ${pkgs.lib.getExe tools.transcribe-local} run --help >/dev/null
          ${pkgs.python313}/bin/python3 -I -S -B -m unittest discover -s ${./tools/transcribe-local}
          touch "$out"
        '';
        embeddings = pkgs.runCommand "embeddings-tests" { } ''
          ${pkgs.python314}/bin/python3 -I -S -B -m unittest discover -s ${self}/tools/embeddings
          touch "$out"
        '';
        clients = pkgs.runCommand "client-tests" { } ''
          export PATH=${pkgs.lib.makeBinPath [ pkgs.ffmpeg-headless ]}:$PATH
          ${tools.transcribe}/bin/transcribe --help
          ${tools.brave-search}/bin/brave-search --help
          ${tools.firecrawl-local}/bin/firecrawl-local --help
          ${pkgs.nodejs_24}/bin/node --test ${./tools}/tests/clients.test.mjs
          touch "$out"
        '';
        media-tools = import ./tools/tests/media-tools.nix {
          inherit pkgs;
          inherit (tools) media-tools;
        };
        video-frames = pkgs.runCommand "video-frames-tests" { } ''
          export PATH=${pkgs.lib.makeBinPath [ pkgs.ffmpeg-headless ]}:$PATH
          export VIDEO_FRAMES=${pkgs.lib.getExe tools.video-frames}
          ${pkgs.python313}/bin/python3 -I -S -B -m unittest discover -s ${./tools}/video-frames
          touch "$out"
        '';
        feed-text = pkgs.runCommand "feed-text-tests" { } ''
          export FEED_TEXT=${pkgs.lib.getExe tools.feed-text}
          ${pkgs.python313}/bin/python3 -I -S -B -m unittest discover -s ${./tools/feed-text}
          touch "$out"
        '';
        document-text = pkgs.runCommand "document-text-tests" { } ''
          export DOCUMENT_TEXT=${pkgs.lib.getExe tools.document-text}
          ${pkgs.python313}/bin/python3 -I -S -B -m unittest discover -s ${./tools/document-text}
          touch "$out"
        '';
      };
    };
}
