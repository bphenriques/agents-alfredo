# Upstream's lockfile lacks resolved and integrity for a third of its entries, so ./package-lock.json replaces it.
{ lib, buildNpmPackage, fetchFromGitHub }:
buildNpmPackage rec {
  pname = "mcpvault";
  version = "0.16.1";

  src = fetchFromGitHub {
    owner = "bitbonsai";
    repo = "mcpvault";
    tag = "v${version}";
    hash = "sha256-pcQhfnXKwPuCkcJQeSw/UY1ngKE4NMclWU9TLh9ruKw=";
  };

  postPatch = "cp ${./package-lock.json} package-lock.json";
  npmDepsHash = "sha256-1zZbW4GdmL5W4UQNeJ3GG37mjlOAHdVllJ+gt8KtZkA=";

  meta = {
    description = "MCP server for Obsidian vaults";
    homepage = "https://github.com/bitbonsai/mcpvault";
    license = lib.licenses.mit;
    mainProgram = "mcpvault";
  };
}
