"""What the meals tests share: fixtures, sample data and helpers."""

import asyncio
import json
import shutil
from datetime import date, timedelta
from urllib.parse import quote

import pytest

import cookidoo.config
import cookidoo.library
from meals import config, current_plan, library, planner, tools

WEEK = [date(2026, 10, 26) + timedelta(n) for n in range(7)]  # Monday to Sunday
WED = "2026-10-28"


def today(monkeypatch, day):
    """Fix the plans' clock to `day` (a date subclass with its own today())."""
    monkeypatch.setattr(current_plan, "today", day.today)


def recipe(id, protein, difficulty="easy", source="library", servings=2):  # 2 servings: one day, no leftovers
    return {
        "source": source,
        "id": id,
        "cookidoo_id": id if source == "cookidoo" else None,
        "name": id,
        "url": f"https://recipes.test/{id}",
        "protein": protein,
        "minutes": 30,
        "difficulty": difficulty,
        "servings": servings,
    }


MAINS = (
    [recipe(f"meat{n}", "meat") for n in range(5)]
    + [recipe(f"fish{n}", "fish") for n in range(5)]
    + [recipe("veg", "vegetarian")]
)
SOUPS = [recipe(f"soup{n}", "vegetarian") for n in range(5)]


def plan(
    span=WEEK, mains=MAINS, planned=None, keep_mains=None, keep_soups=None, exclude=(), recent=frozenset(), wishes=None
):
    return planner.compose(
        span, SOUPS, mains, planned or {}, keep_mains or {}, keep_soups or {}, set(exclude), recent, wishes
    )


def mains_of(p):
    return [d["main"] for d in p["days"]]


def cooked(p):
    """The dishes in the order they are cooked, leftovers left out."""
    return [d["main"] for d in p["days"] if not d["leftover"]]


def kept(p, skip):
    return (
        {d["date"]: d["main"]["id"] for d in p["days"] if d["date"] != skip and not d["leftover"]},
        {b["start"]: b["soup"]["id"] for b in p["soups"]},
    )


@pytest.fixture
def library_dir(tmp_path, monkeypatch):
    for f in config.LIBRARY.rglob("*.cook"):  # copyfile: the store's copies are read-only
        (tmp_path / f.relative_to(config.LIBRARY)).parent.mkdir(exist_ok=True)
        shutil.copyfile(f, tmp_path / f.relative_to(config.LIBRARY))
    monkeypatch.setattr(config, "LIBRARY", tmp_path)
    monkeypatch.setattr(cookidoo.config, "LIBRARY", tmp_path)
    return tmp_path


@pytest.fixture
def fake_cookidoo(tmp_path, monkeypatch):
    """A stand-in for the cookidoo program: answers `week`, records what `plan` and `send` received, or fails on demand."""
    script, sent = tmp_path / "cookidoo", tmp_path / "sent.json"
    script.write_text(f"""#!/bin/sh
[ -e {tmp_path}/fail ] && {{ echo "cookidoo week: Not signed in" >&2; exit 1; }}
[ -e {tmp_path}/slow ] && sleep 5
case "$1" in
  week) echo '{{"2026-10-26": [{{"id": "r20307", "name": "Lasanha de atum", "url": "https://cookidoo.test/r20307"}}]}}' ;;
  plan) cat >> {tmp_path}/planned.jsonl; echo >> {tmp_path}/planned.jsonl; echo '{{}}' ;;
  send) cat > {sent}; echo '{{"recipes": ["r20307"], "items": ["i1"]}}' ;;
esac
""")
    script.chmod(0o755)
    monkeypatch.setattr(config, "COOKIDOO", str(script))
    monkeypatch.setattr(config, "PLAN", tmp_path / "plan.json")
    return tmp_path, sent


def plan_orders(fake):
    path = fake[0] / "planned.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


WORDS = {"salmao": "salmao", "salmon": "salmao", "sal": "sal", "salt": "sal"}


DISHES = [
    {"name": "Esparguete à bolonhesa", "ingredients": ["esparguete", "carne picada"]},
    {"name": "Peixe no forno", "ingredients": ["lombos de salmão"]},
]


def page(path):
    return f"{path}: {config.SITE}/recipe/{quote(path)}.html"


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


SLOW = [{**recipe(f"slow{p}{n}", p, difficulty="medium"), "minutes": 90} for p in ("meat", "fish") for n in range(3)]


BIG = (
    [recipe(f"meat{n}", "meat", servings=4) for n in range(3)]
    + [recipe(f"fish{n}", "fish", servings=4) for n in range(3)]
    + [recipe("party", "fish", servings=6)]
)


@pytest.fixture
def monday(monkeypatch):
    """Today is the plans' Monday, so none of their days has passed."""

    class Monday(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 26)

    today(monkeypatch, Monday)


def adjusted_week(changes):
    found = library.library()
    current_plan.save(
        {
            "start": "2026-10-27",
            "days": 3,
            "exclude": [],
            "plan": planner.compose(WEEK[1:4], found["soup"], found["main"], {}, {}, {}, set()),
        }
    )
    before = current_plan.load()["plan"]
    return before, asyncio.run(tools.adjust_week(changes)), current_plan.load()
