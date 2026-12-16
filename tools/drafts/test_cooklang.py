import subprocess
from pathlib import Path

import pytest

import cookbook
from drafts import config, cooklang, library, model
from server import Refused

from .conftest import NAMES, make_library, recipe


@pytest.mark.parametrize(
    "text,expected",
    [
        ("100g pancetta", {100}),
        ("½ limão", {0.5}),
        ("1,5 l água", {1.5}),
        ("duas cebolas", {2}),
        ("1/2 tsp", {0.5}),
        ("3.8/5", {3.8, 5}),
    ],
)
def test_numbers(text, expected):
    assert expected <= cooklang.numbers(text)


def test_check_empties_a_quantity_the_source_does_not_state():
    r = recipe(("alho", "2", "dentes", "", "alho picado"))
    doubts = cooklang.check(r, NAMES)
    assert r["ingredients"][0]["quantity"] == ""
    assert doubts == ["alho: the source does not say 2 dentes, left empty"]


def test_check_keeps_stated_quantities_and_names_them_in_portuguese():
    r = recipe(
        ("cebolas", "2", "", "", "2 cebolas"),
        ("alho", "6", "dente", "", "6 dente alho"),
        ("garlic", "2", "cloves", "", "2 garlic cloves"),
        ("butter", "1", "tbsp", "", "1 tbsp butter"),
    )
    assert cooklang.check(r, NAMES) == []
    assert [(x["name"], x["quantity"], x["unit"]) for x in r["ingredients"]] == [
        ("cebola", "2", ""),
        ("alho", "6", "dentes"),
        ("alho", "2", "dentes"),
        ("butter", "1", "c. sopa"),
    ]


def test_translate_flags_what_the_model_changed(monkeypatch):
    r = recipe(
        ("alho", "1", "", "peeled", None), name="Garlic toast", steps=["Toast 2 slices.", "Rub with garlic."], notes=[]
    )
    monkeypatch.setattr(
        model,
        "ask_model",
        lambda prompt, schema: {
            "name": "Torrada de alho",
            "steps": ["1. Torrar 3 fatias.", "2. Esfregar com alho."],
            "notes": ["descascado"],
        },
    )
    assert cooklang.translate(r)
    assert (r["name"], r["steps"][1], r["ingredients"][0]["note"]) == (
        "Torrada de alho",
        "Esfregar com alho.",
        "descascado",
    )
    assert r["notes"] == [
        "the name, steps and notes were translated by the model",
        "step 1: the translation changed its numbers",
    ]
    monkeypatch.setattr(
        model, "ask_model", lambda prompt, schema: {"name": r["name"], "steps": r["steps"], "notes": ["descascado"]}
    )
    assert not cooklang.translate(r)


def test_check_flags_an_unused_number_but_not_salt_to_taste():
    r = recipe(("sal", "", "", "", "sal q.b."), ("pancetta", "", "", "", "100g pancetta"))
    assert cooklang.check(r, NAMES) == ["pancetta: no quantity"]


def test_check_flags_missing_fields():
    r = recipe(evidence="Caption:\npancetta", servings=None, steps=[], image=None)
    assert cooklang.check(r, NAMES) == ["no servings in the source", "no steps in the source", "no photo in the source"]


def test_cooklang_parses(tmp_path):
    r = recipe(("cebola", "2", "", "picada (fina)", "2 cebolas"), ("sal", "", "", "", "sal"))
    text = cooklang.cooklang(r, ["sal: no quantity"])
    assert "@cebola{2}(picada fina), @sal{}." in text and "image:" not in text and "tags:" not in text
    assert "---\n\n> Check: sal: no quantity\n\n@cebola" in text
    Path(tmp_path, "Teste.cook").write_text(text)
    subprocess.run(
        [cookbook.COOK, "doctor", "validate", "--strict", "-b", str(tmp_path)], check=True, capture_output=True
    )


def test_cooklang_quotes_what_yaml_would_misread(tmp_path):
    text = cooklang.cooklang(recipe(("sal", "", "", "", "sal"), author="Receitas: rápidas"))
    assert 'author: "Receitas: rápidas"' in text
    Path(tmp_path, "Teste.cook").write_text(text)
    subprocess.run(
        [cookbook.COOK, "doctor", "validate", "--strict", "-b", str(tmp_path)], check=True, capture_output=True
    )


def test_promote_waits_for_every_check_to_be_deleted(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DRAFTS", tmp_path / "drafts")
    monkeypatch.setattr(config, "LIBRARY", tmp_path / "library")
    (config.DRAFTS / "Pratos").mkdir(parents=True)
    config.LIBRARY.mkdir()
    (config.DRAFTS / "Pratos" / "Bom.cook").write_text(
        cooklang.cooklang(recipe(("sal", "", "", "", "sal")), ["no photo in the source"])
    )
    with pytest.raises(Refused, match="1 open check"):
        library.promote("Bom")
    assert not any(config.LIBRARY.iterdir())


def test_promote_refuses_a_draft_outside_a_category_or_a_name_taken_in_another(tmp_path, monkeypatch):
    make_library(
        tmp_path, monkeypatch, "", **{"Sopas/Bom": "---\nservings: 2\ntime: 5\ndifficulty: easy\n---\n\n@sal{}."}
    )
    (config.DRAFTS / "Outros").mkdir(parents=True)
    (config.DRAFTS / "Outros" / "Mau.cook").write_text(
        cooklang.cooklang(recipe(("sal", "", "", "", "sal"), image=None))
    )
    with pytest.raises(Refused, match="in no category"):
        library.promote("Mau")
    (config.DRAFTS / "Pratos").mkdir()
    (config.DRAFTS / "Pratos" / "Bom.cook").write_text(
        cooklang.cooklang(recipe(("sal", "", "", "", "sal"), image=None))
    )
    with pytest.raises(Refused, match="exists already"):
        library.promote("Bom")


def test_a_brazilian_word_is_a_check(tmp_path):
    path = tmp_path / "T.cook"
    path.write_text(
        "---\nservings: 1\ntime: 5\ndifficulty: easy\n---\n\n@sal{}.\n\nUntar a assadeira e polvilhar com gergelim.\n"
    )
    assert cooklang.lint(path) == [
        "'assadeira' is Brazilian: write 'tabuleiro'",
        "'gergelim' is Brazilian: write 'sésamo'",
    ]


def test_a_brazilian_phrase_is_one_check(tmp_path):
    path = tmp_path / "T.cook"
    path.write_text(
        "---\nservings: 1\ntime: 5\ndifficulty: easy\n---\n\n@sal{}.\n\nJuntar a carne moída e a cebolinha verde.\n"
    )
    assert cooklang.lint(path) == [
        "'cebolinha' is Brazilian: write 'cebolinho'",
        "'carne moída' is Brazilian: write 'carne picada'",
    ]


def test_each_component_may_list_its_own_ingredients(tmp_path):
    path = tmp_path / "T.cook"
    path.write_text(
        "---\nservings: 1\ntime: 5\ndifficulty: easy\n---\n\n= Massa =\n\n@sal{1%g}.\n\nMix.\n\n= Molho =\n\n@sal{2%g}.\n\nMix.\n"
    )
    assert cooklang.lint(path) == []


def test_what_cooklang_reads_differently_is_a_check(tmp_path):
    path = tmp_path / "T.cook"
    path.write_text(
        "---\nservings: 1\ntime: 5\ndifficulty: easy\nname: T\n---\n\nUma descrição.\n\n"
        "@Batata{1 kg}, @alho{1%dente}, @folhas de louro{2}.\n\nCozer.\n"
    )
    assert cooklang.lint(path) == [
        "name: not a field formatting.md knows",
        "the first paragraph is not the ingredient list: a description goes in the `description:` field",
        "Batata: {1 kg} is text to cook and does not scale: one number, then % and the unit",
        "Batata: lowercase, as the shop sells it",
        "alho: write 'dente' as 'dentes'",
        "folhas de louro: name the product, 'louro', and put 'folhas' in the unit",
    ]
