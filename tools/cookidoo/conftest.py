"""What the cookidoo tests share: fixtures, sample data and helpers."""

import shutil

import pytest

from cookidoo import config

# Recorded from Cookidoo (r20307), trimmed, as the adapter returns it: the shape the copy works on.
LASANHA = {
    "id": "r20307",
    "name": "Lasanha de atum",
    "url": "https://cookidoo.pt/recipes/recipe/pt-PT/r20307",
    "image": "https://assets.test/lasanha",
    "servings": 6,
    "minutes": 60,
    "active": 35,
    "difficulty": "easy",
    "categories": ["Pratos de peixe e marisco"],
    "notes": [],
    "utensils": ["forno", "pirex"],
    "ingredients": [
        {"name": "queijo da Ilha", "amount": "100 g"},
        {"name": "dentes de alho", "amount": "3"},
        {"name": "fermento p/ bolos", "amount": "1.5 c. chá de"},
        {"name": "sal", "amount": "q.b."},
        {"name": "atum em lata", "amount": "360 g"},
    ],
    "steps": [
        {
            "title": "",
            "texts": [
                "Coloque no copo o queijo e rale <nobr>5 seg/vel 9</nobr>. Retire e reserve.",
                "Adicione o atum e envolva <nobr>5 seg/vel 3</nobr> &amp; sirva @ 180°C.",
            ],
        }
    ],
}


@pytest.fixture
def library_dir(tmp_path, monkeypatch):
    for f in config.LIBRARY.rglob("*.cook"):  # copyfile: the store's copies are read-only
        (tmp_path / f.relative_to(config.LIBRARY)).parent.mkdir(exist_ok=True)
        shutil.copyfile(f, tmp_path / f.relative_to(config.LIBRARY))
    monkeypatch.setattr(config, "LIBRARY", tmp_path)
    return tmp_path


class Http:
    """An aiohttp session whose every request fails with `error`."""

    def __init__(self, error):
        self.error = error

    def get(self, url):
        error = self.error

        class Request:
            async def __aenter__(self):
                raise error

            async def __aexit__(self, *exc):
                return False

        return Request()


RECIPE = [{"id": "r1", "image": "https://assets.test/r1"}]
