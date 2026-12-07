# The tools' tests, against ./fixtures.
{ pkgs, lib, fin }:
let
  fillFile = import ./fill.nix { inherit lib; };
  fixture = { tokenFile = "token.json"; planFile = "plan.json"; library = "${./fixtures}"; site = "https://recipes.test";
              collection = "test"; cookidoo = "cookidoo"; meals = "meals"; drafts = "drafts"; modelUrl = "http://model.test";
              model = "test"; rerankModel = "rerank"; speechUrl = "http://speech.test"; ytDlp = "yt-dlp"; curl = "curl"; magick = "magick";
              cook = lib.getExe pkgs.cook-cli; calendarsRoot = "calendars"; defaultCalendar = "personal"; syncCalendars = "true";
              fin = lib.getExe fin; budgetRoot = "budget"; paperlessUrl = "http://paperless.test"; paperlessUser = "test";
              paperlessPasswordFile = "password"; };
  files = dir: lib.attrNames (builtins.readDir (./. + "/${dir}"));
  dirs = lib.attrNames (lib.filterAttrs (_: type: type == "directory") (builtins.readDir ./.));
  # A folder with __init__.py is a package (./default.nix), one with <name>.py a program or a shared module.
  packages = lib.filter (d: lib.elem "__init__.py" (files d)) dirs;
  singles = lib.filter (d: lib.elem "${d}.py" (files d)) dirs;
  filled = dir: file: pkgs.writeText file (fillFile (./. + "/${dir}/${file}") fixture);
  copy = name: "cp ${filled name "${name}.py"} ${name}.py";
  isTest = f: lib.hasPrefix "test_" f || f == "conftest.py";
  copyPackage = name: lib.concatMapStringsSep "\n" (f: "cp ${filled name f} ${name}/${f}")
    (lib.filter (f: lib.hasSuffix ".py" f && !isTest f) (files name));
  copyTests = dir: to: lib.concatMapStringsSep "\n" (f: "cp ${./. + "/${dir}/${f}"} ${to}${f}")
    (lib.filter (f: lib.hasSuffix ".py" f && isTest f) (files dir));
in
pkgs.runCommand "alfredo-tools-tests" {
  nativeBuildInputs = [ (pkgs.python3.withPackages (ps: with ps; [ cookidoo-api mcp recipe-scrapers icalendar recurring-ical-events tzdata pytest flake8 ])) pkgs.ruff ];
} ''
  export TZ=Europe/Lisbon   # the agenda's local time: stdenv sets UTC, over a derivation attribute
  ruff format --check --config ${../ruff.toml} ${./.}
  ${lib.concatMapStringsSep "\n" copy singles}
  ${lib.concatMapStringsSep "\n" (name: "mkdir ${name}\n${copyPackage name}") packages}
  ${lib.concatMapStringsSep "\n" (dir: copyTests dir "") singles}
  ${lib.concatMapStringsSep "\n" (name: copyTests name "${name}/") packages}
  flake8 --extend-ignore=E501,E203 --exclude "test_*.py,conftest.py" ${toString packages}   # a package's modules: its entry is linted on build
  python -m pytest -q -p no:cacheprovider
  touch $out
''
