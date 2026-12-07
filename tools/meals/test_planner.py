from datetime import date

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from meals import planner

from .conftest import MAINS, SLOW, SOUPS, WED, WEEK, cooked, mains_of, plan, recipe


def test_a_dish_lasts_as_many_days_as_its_servings_feed_the_household():
    mains = [recipe(f"meat{n}", "meat", servings=4) for n in range(3)] + [
        recipe(f"fish{n}", "fish", servings=4) for n in range(3)
    ]
    p = plan(mains=mains)
    assert [d["leftover"] for d in p["days"]] == [False, True, False, True, False, True, False]
    assert all(d["main"] == p["days"][i - 1]["main"] for i, d in enumerate(p["days"]) if d["leftover"])
    assert not any(planner.clash(a, b) for a, b in zip(cooked(p), cooked(p)[1:])) and p["notes"] == []


def test_a_my_week_dish_brings_its_leftovers():
    p = plan(planned={WED: recipe("lasanha", "fish", source="cookidoo", servings=6)})
    assert [d["main"]["id"] for d in p["days"][2:5]] == ["lasanha"] * 3 and [d["leftover"] for d in p["days"][2:5]] == [
        False,
        True,
        True,
    ]
    assert not any(planner.clash(a, b) for a, b in zip(cooked(p), cooked(p)[1:]))


def test_week_follows_the_rules():
    p = plan()
    mains = mains_of(p)
    assert len({m["id"] for m in mains}) == 7
    assert not any(planner.clash(a, b) for a, b in zip(mains, mains[1:]))
    assert [(b["start"], b["end"]) for b in p["soups"]] == [
        ("2026-10-26", "2026-10-28"),
        ("2026-10-29", "2026-10-31"),
        ("2026-11-01", "2026-11-01"),
    ]
    assert p["notes"] == []


def test_my_week_is_kept_and_respected():
    cookidoo = recipe("lasanha", "fish", source="cookidoo")
    p = plan(planned={WED: cookidoo})
    days = {d["date"]: d for d in p["days"]}
    assert days[WED]["main"] == cookidoo and days[WED]["fixed"] == "cookidoo"
    assert not any(planner.clash(a, b) for a, b in zip(mains_of(p), mains_of(p)[1:]))


@pytest.mark.parametrize(
    "text, iso",
    [
        ("quarta", WED),
        ("qua", WED),
        ("28/10", WED),
        (WED, WED),
        ("sabado", "2026-10-31"),
        ("4f", WED),
        ("4ª feira", WED),
    ],
)
def test_resolve(text, iso):
    assert planner.resolve({"plan": plan()}, text) == iso


def test_resolve_a_dish_of_the_plan():
    p = plan()
    dish = next(d for d in p["days"] if d["main"] and d["date"] != WEEK[0].isoformat())
    assert planner.resolve({"plan": p}, dish["main"]["name"].upper()) == dish["date"]


def test_resolve_outside_the_plan():
    with pytest.raises(ToolError):
        planner.resolve({"plan": plan()}, "15/11")


def test_recent_dishes_come_last_among_those_that_fit():
    first = plan(span=WEEK[:4])  # uses 4 of the 11 mains, leaving enough of each protein
    again = plan(span=WEEK[:4], recent={m["id"] for m in mains_of(first)})
    assert not {m["id"] for m in mains_of(first)} & {m["id"] for m in mains_of(again)}
    assert not any(planner.clash(a, b) for a, b in zip(mains_of(again), mains_of(again)[1:]))


def test_a_limit_keeps_every_main_quick_and_easy():
    wishes = {d.isoformat(): {"limit": {"max_minutes": 30, "difficulty": "easy"}} for d in WEEK}
    p = planner.compose(WEEK, SOUPS, MAINS + SLOW, {}, {}, {}, set(), wishes=wishes)
    assert all(m["minutes"] <= 30 and m["difficulty"] == "easy" for m in mains_of(p))


def test_a_day_limit_that_nothing_fits_says_so():
    p = planner.compose(
        WEEK[:2], SOUPS, SLOW, {}, {}, {}, set(), wishes={WEEK[0].isoformat(): {"limit": {"max_minutes": 20}}}
    )
    assert mains_of(p)[0] is None and p["notes"] == ["seg 26/10: não há mais pratos (até 20 min) por usar."]


def test_within_needs_the_field_it_limits():
    assert not planner.within({"minutes": None, "difficulty": "easy"}, {"max_minutes": 30})
    assert planner.within({"minutes": 40, "difficulty": "medium"}, {"difficulty": "medium"})
    with pytest.raises(ToolError):
        planner.check(30, "quick")


def test_a_dish_named_like_a_weekday_is_a_dish():
    p = plan()
    day = next(d for d in p["days"] if d["main"] and date.fromisoformat(d["date"]).weekday() != 3)
    day["main"] = {**day["main"], "name": "Quiche de legumes"}
    assert planner.resolve({"plan": p}, "quiche") == day["date"]


def test_a_dayless_wish_skips_a_day_my_week_fixed_and_a_limit_holds_the_week():
    stored, limit = planner.place(
        [{"ingredient": "salmão"}, {"max_minutes": 90}], WEEK[:3], {"2026-10-26"}, {}, None, WEEK[0]
    )
    assert stored == {"2026-10-27": {"ingredient": "salmão"}} and limit == {"max_minutes": 90}
