import cookbook as r


def test_read_parses_a_recipe_from_text():
    recipe = r.read(text="---\nservings: 2\n---\n\n@ovo{2}.\n\nCozer.\n")
    assert recipe["metadata"]["map"]["servings"] == 2
    assert [i["name"] for i in recipe["ingredients"]] == ["ovo"]


def test_write_replaces_a_file_whole_and_leaves_no_temporary(tmp_path):
    path = tmp_path / "recipe.cook"
    r.write(path, "old")
    r.write(path, "new")
    r.write(tmp_path / "photo.jpg", b"jpg")
    assert path.read_text() == "new" and (tmp_path / "photo.jpg").read_bytes() == b"jpg"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["photo.jpg", "recipe.cook"]
