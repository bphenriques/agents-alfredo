import pytest

from drafts import config, cooklang, drafting, sources
from server import Refused

from .conftest import make_library, recipe


def test_new_takes_the_name_and_category_the_user_gave(tmp_path, monkeypatch):
    make_library(tmp_path, monkeypatch, "")
    monkeypatch.setattr(cooklang, "translate", lambda r, keep_name: False)
    monkeypatch.setattr(
        sources,
        "from_text",
        lambda text: recipe(
            ("ovo", "1", "", "", None),
            evidence=text,
            name="Pequeno-almoço",
            category="Sobremesas",
            image=None,
            notes=[],
        ),
    )
    drafting.new(None, "1 ovo", "Ovo cozido", "Pequeno-almoço")
    assert (config.DRAFTS / "Pequeno-almoço" / "Ovo cozido.cook").exists()


def test_new_saves_no_photo_that_is_not_a_web_address(tmp_path, monkeypatch):
    make_library(tmp_path, monkeypatch, "")
    monkeypatch.setattr(cooklang, "translate", lambda r, keep_name: False)
    monkeypatch.setattr(
        sources,
        "from_page",
        lambda url: recipe(("sal", "", "", "", "sal"), name="Bom", image="file:///etc/passwd", notes=[]),
    )
    drafting.new("https://example.test/r", None)
    assert "the photo could not be saved: file:///etc/passwd" in (config.DRAFTS / "Pratos" / "Bom.cook").read_text()
    assert not (config.DRAFTS / "Pratos" / "Bom.jpg").exists()


def test_new_keeps_an_existing_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DRAFTS", tmp_path)
    monkeypatch.setattr(cooklang, "translate", lambda r, keep_name: False)
    monkeypatch.setattr(sources, "from_page", lambda url: recipe(("sal", "", "", "", "sal"), name="Bom"))
    (tmp_path / "Sopas").mkdir()
    (tmp_path / "Sopas" / "bom.cook").write_text("edited")  # in any folder, in any case
    with pytest.raises(Refused):
        drafting.new("https://example.test/r", None)
    assert (tmp_path / "Sopas" / "bom.cook").read_text() == "edited" and not (tmp_path / "Pratos").exists()
