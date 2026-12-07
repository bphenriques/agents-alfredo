import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError

import cookidoo.config
import cookidoo.library
from cookidoo.conftest import LASANHA
from meals import library, planner, week

from .conftest import WEEK


def test_a_synced_copy_is_planned_and_sent_by_its_cookidoo_id(library_dir):
    cookidoo.library.apply([LASANHA], {})
    found = library.library()
    copy = next(r for r in found["main"] if r["name"] == "Lasanha de atum")
    assert copy["source"] == "cookidoo" and copy["cookidoo_id"] == "r20307" and copy["protein"] == "fish"
    p = planner.compose(WEEK[:3], found["soup"], [copy], {}, {}, {}, set())  # 6 servings: it lasts all three days
    cookidoo_recipes, items = week.groceries({"plan": p})
    assert week.my_week_dishes({"plan": p}) == [["2026-10-26", "r20307"]] and [
        r["cookidoo_id"] for r in cookidoo_recipes
    ] == ["r20307"]
    assert not any(name == "atum em lata" for name, _ in items)  # Cookidoo's own list covers it


def test_my_week_maps_onto_the_synced_copy(library_dir, fake_cookidoo):
    cookidoo.library.apply([LASANHA], {})
    soups, mains, planned, notes, recently = asyncio.run(week.gather(WEEK[:3]))
    assert (
        planned["2026-10-26"]["name"] == "Lasanha de atum"
        and planned["2026-10-26"]["protein"] == "fish"
        and notes == []
    )


def test_cookidoo_down_still_plans_with_a_note(library_dir, fake_cookidoo):
    (fake_cookidoo[0] / "fail").touch()
    soups, mains, planned, notes, recently = asyncio.run(week.gather(WEEK[:3]))
    assert (
        planned == {}
        and mains
        and notes == ["Sem acesso ao Cookidoo (cookidoo week: Not signed in): o plano não tem em conta o My week."]
    )


def test_a_hung_cookidoo_ends_in_a_clear_error_not_a_hung_chat(library_dir, fake_cookidoo, monkeypatch):
    (fake_cookidoo[0] / "slow").touch()
    monkeypatch.setattr(week, "COOKIDOO_TIMEOUT", 1)
    with pytest.raises(ToolError, match="no answer from Cookidoo in 1 s"):
        asyncio.run(week.cookidoo("week", "2026-10-26", "7"))
