# The tools' tests, against ./fixtures.
{ pkgs, lib, fin }:
let
  fill = name: import ./fill.nix { inherit lib; } (./. + "/${name}/${name}.py");
  fixture = { tokenFile = "token.json"; planFile = "plan.json"; library = "${./fixtures}"; site = "https://recipes.test";
              collection = "test"; cookidoo = "cookidoo"; meals = "meals"; drafts = "drafts"; modelUrl = "http://model.test";
              model = "test"; rerankModel = "rerank"; speechUrl = "http://speech.test"; ytDlp = "yt-dlp"; curl = "curl"; magick = "magick";
              cook = lib.getExe pkgs.cook-cli; calendarsRoot = "calendars"; defaultCalendar = "personal"; syncCalendars = "true";
              fin = lib.getExe fin; budgetRoot = "budget"; paperlessUrl = "http://paperless.test"; paperlessUser = "test";
              paperlessPasswordFile = "password"; };
  modules = [ "recipes" "language" "server" ];
  programs = [ "cookidoo" "meals" "drafts" "agenda" "budget" "documents" ];
  copy = name: "cp ${pkgs.writeText "${name}.py" (fill name fixture)} ${name}.py";
in
pkgs.runCommand "alfredo-tools-tests" {
  nativeBuildInputs = [ (pkgs.python3.withPackages (ps: with ps; [ cookidoo-api mcp recipe-scrapers icalendar recurring-ical-events tzdata pytest ])) ];
} ''
  export TZ=Europe/Lisbon   # the agenda's local time: stdenv sets UTC, over a derivation attribute
  ${lib.concatMapStringsSep "\n" copy (modules ++ programs)}
  ${lib.concatMapStringsSep "\n" (name: "cp ${./. + "/${name}/test_${name}.py"} test_${name}.py") (modules ++ programs)}
  python -m pytest -q -p no:cacheprovider
  touch $out
''
