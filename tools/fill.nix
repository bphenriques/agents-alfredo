# A file with its @placeholders@ filled. One left unfilled fails the build.
{ lib }:
file: values:
let
  text = builtins.replaceStrings (map (k: "@${k}@") (builtins.attrNames values)) (builtins.attrValues values)
    (builtins.readFile file);
  left = builtins.filter builtins.isList (builtins.split "@([A-Za-z]+)@" text);
in
lib.throwIf (left != [ ]) "${baseNameOf file}: no value for ${lib.concatMapStringsSep ", " (m: "@${builtins.head m}@") left}" text
