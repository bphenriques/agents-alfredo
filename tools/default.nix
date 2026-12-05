# Alfredo's programs, tested on build. Each sits in its own folder, and recipes, language and server are the modules they share.
{ pkgs, lib, facts, fin }:
let
  inherit (facts) recipesRoot recipesUrl stateRoot cookidooCollection modelUrl model rerankModel speechUrl calendarsRoot defaultCalendar syncCalendars budgetRoot
    paperlessUrl paperlessUser paperlessPasswordFile;

  fill = import ./fill.nix { inherit lib; };
  tests = import ./tests.nix { inherit pkgs lib fin; };

  shared = name: values: pkgs.python3Packages.toPythonModule
    (pkgs.writeTextDir "${pkgs.python3.sitePackages}/${name}.py" (fill name values));
  recipes = shared "recipes" { cook = lib.getExe pkgs.cook-cli; };
  language = shared "language" { };
  server = shared "server" { };
  mcp = [ server pkgs.python3Packages.mcp ];   # what an MCP server needs

  # Depending on the tests means a failing program never builds, so it never deploys.
  program = name: libraries: values: (pkgs.writers.writePython3Bin name { libraries = [ recipes language ] ++ libraries; flakeIgnore = [ "E501" ]; }
    (fill name values)).overrideAttrs { inherit tests; };

  # On the state volume, writable: every refresh rotates the token.
  cookidoo = program "cookidoo" [ pkgs.python3Packages.cookidoo-api ] {
    tokenFile = "${stateRoot}/cookidoo-token.json"; library = "${recipesRoot}/library"; collection = cookidooCollection;
  };
  meals = program "meals" mcp {
    library = "${recipesRoot}/library"; site = recipesUrl; cookidoo = lib.getExe cookidoo; inherit modelUrl rerankModel;
    planFile = "${stateRoot}/meals-plan.json";
  };
  # Drafts sit beside the library, so the site, plans and shopping lists never see them.
  drafts = program "drafts" (mcp ++ [ pkgs.python3Packages.recipe-scrapers ]) {
    library = "${recipesRoot}/library"; drafts = "${recipesRoot}/drafts"; meals = lib.getExe meals; inherit modelUrl model speechUrl;
    ytDlp = lib.getExe pkgs.yt-dlp; curl = lib.getExe pkgs.curl; magick = lib.getExe' pkgs.imagemagick "magick";
  };
  agenda = program "agenda" (mcp ++ (with pkgs.python3Packages; [ icalendar recurring-ical-events tzdata ])) {
    inherit calendarsRoot defaultCalendar syncCalendars;
  };
  # fin parses, sums and edits the tables; the tool only resolves rows and words the replies.
  budget = program "budget" mcp { fin = lib.getExe fin; inherit budgetRoot; };
  # Read-only: the login sees only the documents shared with it in Paperless.
  documents = program "documents" mcp { inherit paperlessUrl paperlessUser paperlessPasswordFile; };
in
{
  inherit cookidoo meals drafts agenda budget documents;
}
