import pytest

from drafts import config, cooklang, drafting, library, model
from server import Refused

from .conftest import make_library, recipe


def test_promote_refuses_a_draft_that_does_not_validate(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DRAFTS", tmp_path / "drafts")
    monkeypatch.setattr(config, "LIBRARY", tmp_path / "library")
    (config.DRAFTS / "Pratos").mkdir(parents=True)
    config.LIBRARY.mkdir()
    (config.DRAFTS / "Pratos" / "Mau.cook").write_text("---\nservings: [\n---\n\nMix.\n")
    with pytest.raises(Refused):
        library.promote("Mau")
    assert not any(config.LIBRARY.iterdir())


def test_promote_writes_what_formatting_asks_into_the_draft(tmp_path, monkeypatch):
    make_library(tmp_path, monkeypatch, "")
    (config.DRAFTS / "Pratos").mkdir(parents=True)
    (config.DRAFTS / "Pratos" / "Bom.cook").write_text(
        "---\nservings: 2\ndifficulty: easy\n---\n\n@manteiga{20%gramas}, @manteiga{5%g}, @ovo{2%unidades}.\n\nMix.\n"
    )
    (config.DRAFTS / "Pratos" / "Bom.jpg").write_bytes(b"jpg")
    with pytest.raises(Refused, match="4 fix"):
        library.promote("Bom")
    text = (config.DRAFTS / "Pratos" / "Bom.cook").read_text()
    assert text.startswith("---\nservings: 2\n") and "---\n\n> Check: no time\n" in text
    assert "> Check: manteiga: write 'gramas' as 'g'\n> Check: ovo: a plain count has no unit, not 'unidades'\n" in text
    assert not (config.LIBRARY / "Pratos").exists()


def test_promote_moves_draft_and_photo(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DRAFTS", tmp_path / "drafts")
    monkeypatch.setattr(config, "LIBRARY", tmp_path / "library")
    (config.DRAFTS / "Sopas").mkdir(parents=True)
    config.LIBRARY.mkdir()
    (config.DRAFTS / "Sopas" / "Bom.cook").write_text(cooklang.cooklang(recipe(("sal", "", "", "", "sal"))))
    (config.DRAFTS / "Sopas" / "Bom.jpg").write_bytes(b"jpg")
    library.promote("bom")
    assert sorted(p.relative_to(config.LIBRARY).as_posix() for p in config.LIBRARY.rglob("*.*")) == [
        "Sopas/Bom.cook",
        "Sopas/Bom.jpg",
    ]
    assert not any((config.DRAFTS / "Sopas").iterdir())


def test_missing_reads_cook_doctor(tmp_path, monkeypatch):
    make_library(tmp_path, monkeypatch, "[laticínios]\nbutter\n", **{"Pratos/T": "@butter{1%g}, @pancetta{2%g}."})
    assert library.missing(config.LIBRARY) == {"pancetta": ["Pratos/T.cook"]}


def test_aisle_joins_adds_and_never_names_a_product_twice(tmp_path, monkeypatch):
    make_library(
        tmp_path,
        monkeypatch,
        "[legumes]\ncebola|cebolas\n\n[mercearia]\nsal\n",
        **{"Pratos/T": "@onion{1}, @pancetta{2%g}, @sal{}."},
    )
    monkeypatch.setattr(
        model,
        "ask_model",
        lambda prompt, schema: {
            "items": [
                {"name": "onion", "section": "legumes", "joins": "cebola", "names": ["onions", "cebola"]},
                {"name": "pancetta", "section": "mercearia", "joins": "", "names": ["sal"]},
            ]
        },
    )
    drafting.aisle()
    assert (
        config.DRAFTS / "aisle.conf"
    ).read_text() == "[legumes]\ncebola|cebolas|onion|onions\n\n[mercearia]\nsal\npancetta\n"
    library.promote("aisle.conf")
    assert (
        config.LIBRARY / "config" / "aisle.conf.bak"
    ).read_text() == "[legumes]\ncebola|cebolas\n\n[mercearia]\nsal\n"
    assert library.missing(config.LIBRARY) == {}


def test_promote_replaces_a_recipe_carries_its_photo_and_has_meals_relink_the_plans(tmp_path, monkeypatch):
    make_library(
        tmp_path,
        monkeypatch,
        "",
        **{"Pratos/Garlic toast": "---\nservings: 2\ntime: 10\ndifficulty: easy\n---\n\n@alho{1}."},
    )
    (config.LIBRARY / "Pratos" / "Garlic toast.jpg").write_bytes(b"jpg")
    relinked = []
    monkeypatch.setattr(
        library, "relink", lambda old, new: relinked.append((library.ident(old), library.ident(new))) or 2
    )
    (config.DRAFTS / "Pequeno-almoço").mkdir(parents=True)
    (config.DRAFTS / "Pequeno-almoço" / "Torrada de alho.cook").write_text(
        "---\nservings: 2\ntime: 10\ndifficulty: easy\n---\n\n@alho{1}.\n\nTorrar.\n"
    )
    assert "and 2 plan(s) were relinked" in library.promote("Torrada de alho", "Garlic toast")
    assert relinked == [("Pratos/Garlic toast", "Pequeno-almoço/Torrada de alho")]
    assert sorted(
        p.relative_to(config.LIBRARY).as_posix()
        for p in config.LIBRARY.glob("*/*.*")
        if p.parent.name not in ("plans", "config")
    ) == ["Pequeno-almoço/Torrada de alho.cook", "Pequeno-almoço/Torrada de alho.jpg"]
    moved = config.LIBRARY / "Pequeno-almoço" / "Torrada de alho.cook"
    assert (config.DRAFTS / "Garlic toast.cook.old").exists() and moved.with_suffix(".jpg").read_bytes() == b"jpg"


def test_promote_keeps_the_replaced_photo_when_the_draft_has_its_own(tmp_path, monkeypatch):
    make_library(
        tmp_path,
        monkeypatch,
        "",
        **{"Pequeno-almoço/Garlic toast": "---\nservings: 2\ntime: 10\ndifficulty: easy\n---\n\n@alho{1}."},
    )
    (config.LIBRARY / "Pequeno-almoço" / "Garlic toast.jpg").write_bytes(b"old")
    (config.DRAFTS / "Pequeno-almoço").mkdir(parents=True)
    (config.DRAFTS / "Pequeno-almoço" / "Torrada de alho.cook").write_text(
        "---\nservings: 2\ntime: 10\ndifficulty: easy\n---\n\n@alho{1}.\n\nTorrar.\n"
    )
    (config.DRAFTS / "Pequeno-almoço" / "Torrada de alho.jpg").write_bytes(b"new")
    library.promote("Torrada de alho", "Garlic toast")
    assert sorted(p.name for p in (config.LIBRARY / "Pequeno-almoço").iterdir()) == [
        "Torrada de alho.cook",
        "Torrada de alho.jpg",
    ]
    assert (config.DRAFTS / "Garlic toast.jpg.old").read_bytes() == b"old"
