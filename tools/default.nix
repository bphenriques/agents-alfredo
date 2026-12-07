# Alfredo's programs, tested on build. Each sits in its own folder, and recipes, language and server are the modules they share.
{ pkgs, lib, facts, fin }:
let
  inherit (facts) recipesRoot recipesUrl stateRoot cookidooCollection modelUrl model rerankModel speechUrl calendarsRoot defaultCalendar syncCalendars budgetRoot
    paperlessUrl paperlessUser paperlessPasswordFile;

  fillFile = import ./fill.nix { inherit lib; };
  fill = name: fillFile (./. + "/${name}/${name}.py");
  tests = import ./tests.nix { inherit pkgs lib fin; };

  shared = name: values: pkgs.python3Packages.toPythonModule
    (pkgs.writeTextDir "${pkgs.python3.sitePackages}/${name}.py" (fill name values));
  recipes = shared "recipes" { cook = lib.getExe pkgs.cook-cli; };
  language = shared "language" { };
  server = shared "server" { };
  mcp = [ server pkgs.python3Packages.mcp ];   # what an MCP server needs

  # A program in several modules: its folder installs as the package of its name, every file but the tests.
  package = name: values: pkgs.python3Packages.toPythonModule (pkgs.symlinkJoin {
    name = "${name}-package";
    paths = map (file: pkgs.writeTextDir "${pkgs.python3.sitePackages}/${name}/${file}" (fillFile (./. + "/${name}/${file}") values))
      (lib.filter (f: lib.hasSuffix ".py" f && !lib.hasPrefix "test_" f && f != "conftest.py") (lib.attrNames (builtins.readDir (./. + "/${name}"))));
  });

  # Depending on the tests means a failing program never builds, so it never deploys. The tests share one environment,
  # so `--help`, which imports everything first, is what catches a library missing from a program's own list.
  # E501 and E203 are ruff format's layout.
  script = name: libraries: text: (pkgs.writers.writePython3Bin name { inherit libraries; flakeIgnore = [ "E501" "E203" ]; } text).overrideAttrs (old: {
      inherit tests;
      buildCommand = old.buildCommand + "\n$out/bin/${name} --help > /dev/null\n";
    });
  program = name: libraries: values: script name libraries (fill name values);
  packaged = name: libraries: values: script name (libraries ++ [ (package name values) ]) "from ${name}.tools import main\n\nmain()\n";

  # On the state volume, writable: every refresh rotates the token.
  cookidoo = packaged "cookidoo" [ recipes pkgs.python3Packages.cookidoo-api ] {
    tokenFile = "${stateRoot}/cookidoo-token.json"; library = "${recipesRoot}/library"; collection = cookidooCollection;
  };
  meals = packaged "meals" (mcp ++ [ recipes language ]) {
    library = "${recipesRoot}/library"; site = recipesUrl; cookidoo = lib.getExe cookidoo; inherit modelUrl rerankModel;
    planFile = "${stateRoot}/meals-plan.json";
  };
  # Drafts sit beside the library, so the site, plans and shopping lists never see them.
  drafts = packaged "drafts" (mcp ++ [ recipes pkgs.python3Packages.recipe-scrapers ]) {
    library = "${recipesRoot}/library"; drafts = "${recipesRoot}/drafts"; meals = lib.getExe meals; inherit modelUrl model speechUrl;
    ytDlp = lib.getExe pkgs.yt-dlp; curl = lib.getExe pkgs.curl; magick = lib.getExe' pkgs.imagemagick "magick";
  };
  agenda = packaged "agenda" (mcp ++ [ language ] ++ (with pkgs.python3Packages; [ icalendar recurring-ical-events tzdata ])) {
    inherit calendarsRoot defaultCalendar syncCalendars;
  };
  # fin parses, sums and edits the tables. The tool only resolves rows and words the replies.
  budget = program "budget" (mcp ++ [ language ]) { fin = lib.getExe fin; inherit budgetRoot; };
  # Read-only: the login sees what Paperless shows it.
  documents = program "documents" (mcp ++ [ language ]) { inherit paperlessUrl paperlessUser paperlessPasswordFile; };
in
{
  inherit cookidoo meals drafts agenda budget documents;
}
