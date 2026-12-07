"""What the drafts tests share: fixtures, sample data and helpers."""

import email.message
import io

from drafts import config, library

NAMES = {
    "cebola": "cebola",
    "cebolas": "cebola",
    "onion": "cebola",
    "onions": "cebola",
    "alho": "alho",
    "garlic": "alho",
}


def recipe(*ingredients, evidence=None, **extra):
    return {
        "servings": 4,
        "time": 30,
        "prep": None,
        "cook": None,
        "category": "Pratos",
        "difficulty": "easy",
        "url": "https://example.test/r",
        "author": None,
        "image": "https://example.test/r.jpg",
        "steps": ["Mix."],
        "evidence": evidence,
        "ingredients": [dict(zip(("name", "quantity", "unit", "note", "line"), x)) for x in ingredients],
    } | extra


class Page(io.BytesIO):
    headers = email.message.Message()


def make_library(tmp_path, monkeypatch, conf, **recipes):
    monkeypatch.setattr(config, "DRAFTS", tmp_path / "drafts")
    monkeypatch.setattr(config, "LIBRARY", tmp_path / "library")
    monkeypatch.setattr(library, "relink", lambda old, new: 0)  # meals' own, tested there
    (config.LIBRARY / "config").mkdir(parents=True)
    (config.LIBRARY / "config" / "aisle.conf").write_text(conf)
    for name, body in recipes.items():
        (config.LIBRARY / f"{name}.cook").parent.mkdir(exist_ok=True)
        (config.LIBRARY / f"{name}.cook").write_text(f"{body}\n\nMix.\n")
