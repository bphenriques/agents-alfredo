"""What the recipes tests share: fixtures, sample data and helpers."""

import json
import shutil
from datetime import date
from urllib.parse import quote

import pytest

import cookidoo.config
from recipes import config, library, orders

WORDS = {"salmao": "salmao", "salmon": "salmao", "sal": "sal", "salt": "sal"}


DISHES = [
    {"name": "Esparguete à bolonhesa", "ingredients": ["esparguete", "carne picada"]},
    {"name": "Peixe no forno", "ingredients": ["lombos de salmão"]},
]


def page(path):
    return f"{path}: {config.SITE}/recipe/{quote(path)}.html"


@pytest.fixture
def library_dir(tmp_path, monkeypatch):
    for f in config.LIBRARY.rglob("*.cook"):  # copyfile: the store's copies are read-only
        (tmp_path / f.relative_to(config.LIBRARY)).parent.mkdir(exist_ok=True)
        shutil.copyfile(f, tmp_path / f.relative_to(config.LIBRARY))
    monkeypatch.setattr(config, "LIBRARY", tmp_path)
    monkeypatch.setattr(cookidoo.config, "LIBRARY", tmp_path)
    return tmp_path


@pytest.fixture
def monday(monkeypatch):
    monkeypatch.setattr(orders, "today", lambda: date(2026, 10, 26))


@pytest.fixture
def fake_cookidoo(tmp_path, monkeypatch):
    """A stand-in for the cookidoo program: keeps the order `add` received and answers with `reply`, the counts of
    what it added."""
    script, order, reply = tmp_path / "cookidoo", tmp_path / "order.json", tmp_path / "reply.json"
    script.write_text(f"""#!/bin/sh
[ -e {tmp_path}/fail ] && {{ echo "cookidoo add: Not signed in" >&2; exit 1; }}
case "$1" in
  add) cat > {order}; cat {reply} ;;
esac
""")
    script.chmod(0o755)
    monkeypatch.setattr(config, "COOKIDOO", str(script))

    def answer(**added):
        reply.write_text(json.dumps({"week": 0, "recipes": 0, "items": 0} | added))
        return lambda: json.loads(order.read_text())

    return answer


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No reranker unless a test brings one."""

    def unreachable(req, timeout):
        raise OSError("offline")

    monkeypatch.setattr(library.urllib.request, "urlopen", unreachable)


class Reply:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.data


@pytest.fixture
def reranker(monkeypatch):
    """A reranker that scores each card by the given {dish name: score}, and keeps the cards it was sent."""
    seen, scores = [], {}

    def rerank(req, timeout):
        docs = json.loads(req.data)["documents"]
        seen.extend(docs)
        ranked = sorted(((scores.get(d.split(" (")[0], 0.0), i) for i, d in enumerate(docs)), reverse=True)
        return Reply({"results": [{"index": i, "relevance_score": s} for s, i in ranked]})

    monkeypatch.setattr(library.urllib.request, "urlopen", rerank)
    return seen, scores
