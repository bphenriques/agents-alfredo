{
  description = "Alfredo: a household assistant for hermes-agent on a local model";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
    fin = {
      url = "github:bphenriques/obsidian-fin-budgeting";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, fin, ... }:
    let
      system = "x86_64-linux";   # cook-mcp ships no other build
      pkgs = nixpkgs.legacyPackages.${system};
      example = {
        vaultRoot = "/var/lib/vault"; recipesRoot = "/var/lib/recipes"; stateRoot = "/var/lib/hermes";
        recipesUrl = "https://recipes.test"; modelUrl = "http://model.test"; model = "test"; rerankModel = "rerank";
        speechUrl = "http://speech.test"; cookidooCollection = "test";
        calendarsRoot = "/var/lib/calendars"; defaultCalendar = "personal"; syncCalendars = "/bin/true";
        budgetRoot = "/var/lib/vault/finance";
        paperlessUrl = "https://documents.example.com"; paperlessUser = "assistant"; paperlessPasswordFile = "/run/credentials/paperless-password";
      };
    in
    {
      # The host passes its facts (paths, endpoints, model) and runs the result under hermes-agent's NixOS module.
      lib.alfredo = { pkgs, facts }: import ./. { inherit pkgs facts; inherit (pkgs) lib; fin = fin.packages.${pkgs.stdenv.hostPlatform.system}.default; };

      packages.${system} = {
        cook-mcp = pkgs.callPackage ./packages/cook-mcp.nix { };
        mcpvault = pkgs.callPackage ./packages/mcpvault { };
      };

      checks.${system} = {
        tools = import ./tools/tests.nix { inherit pkgs; inherit (pkgs) lib; fin = fin.packages.${system}.default; };
        definition = pkgs.writeText "alfredo.json" (builtins.toJSON { inherit (self.lib.alfredo { inherit pkgs; facts = example; }) settings mcpServers; });
      };
    };
}
