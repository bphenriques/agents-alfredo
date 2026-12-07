import asyncio
import json
import re
import subprocess

import cookidoo.config
import cookidoo.library
import recipes
from cookidoo.conftest import LASANHA
from meals import config, current_plan, library, planner, week

from .conftest import WED, WEEK, plan, recipe


def test_swapping_a_day_of_leftovers_changes_the_dish_they_come_from():
    mains = [recipe(f"meat{n}", "meat", servings=4) for n in range(4)] + [
        recipe(f"fish{n}", "fish", servings=4) for n in range(4)
    ]
    state = {"plan": plan(mains=mains)}
    assert (
        current_plan.cooked_on(state, "2026-10-27") == "2026-10-26"
        and current_plan.cooked_on(state, "2026-10-26") == "2026-10-26"
    )


def test_a_draft_asks_to_be_saved_and_a_committed_plan_links_its_page():
    draft = current_plan.summary({"start": "2026-10-26", "plan": plan()})
    lines = draft.splitlines()
    assert (
        lines[0] == "| Dia | Jantar | Sopa |"
        and lines[2].startswith("| seg 26/10 | ")
        and lines[3].endswith(" | sobras |")
    )
    assert lines[-1] == "Rascunho, ainda não guardado. Guardo este plano?" and "https://" not in draft
    committed = current_plan.summary({"start": "2026-10-26", "plan": plan(), "committed": True})
    assert committed.splitlines()[-1] == "Plano guardado: https://recipes.test/menu/plans/2026-10-26.html"


def test_the_summary_names_the_leftovers():
    meat = recipe("meat", "meat", servings=4)
    lines = current_plan.summary({"start": "2026-10-26", "plan": plan(span=WEEK[:2], mains=[meat])}).splitlines()
    assert lines[2].startswith("| seg 26/10 | meat | soup") and lines[3] == "| ter 27/10 | sobras de meat | sobras |"


def test_a_my_week_dish_outside_the_library_is_plain_text_in_the_menu():
    text = current_plan.menu(plan(planned={WED: recipe("lasanha", "fish", source="cookidoo")}))
    assert "- lasanha (Cookidoo)" in text and "@./lasanha" not in text
    assert text.count("\n== ") == 7 and "Jantar: \\\n- @./" in text


def test_what_a_commit_put_in_my_week_is_not_a_fixed_day(library_dir, fake_cookidoo):
    cookidoo.library.apply([LASANHA], {})
    current_plan.save({"start": "2026-10-26", "days": 3, "in_week": [["2026-10-26", "r20307"]], "plan": {}})
    assert asyncio.run(week.gather(WEEK[:3])).planned == {}


def test_the_menu_is_cooklang_that_cook_can_shop_from_and_is_written_once(library_dir):
    found = library.library()
    state = {
        "start": "2026-10-26",
        "days": 4,
        "plan": planner.compose(WEEK[:4], found["soup"], found["main"], {}, {}, {}, set()),
    }
    current_plan.write_menu(state)
    path = library_dir / "plans" / "2026-10-26.menu"
    out = subprocess.run(
        [recipes.COOK, "shopping-list", "--plain", "plans/2026-10-26.menu"],
        cwd=library_dir,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert re.search(
        r"alho\s+4 dentes", out
    )  # both mains and the soup, followed through the references, leftovers once
    assert "- sobras: " in path.read_text()
    before = path.stat().st_mtime_ns
    current_plan.write_menu(state)
    assert path.stat().st_mtime_ns == before


def test_relink_points_the_plans_at_a_moved_recipe(library_dir, tmp_path, monkeypatch):
    (library_dir / "plans").mkdir(exist_ok=True)
    (library_dir / "plans" / "w.menu").write_text(
        "- @./Pratos/Garlic toast{} \\\n- sobras: Garlic toast \\\n- sobras: Garlic toast rústico\n"
    )
    dish = {
        "source": "library",
        "id": "Pratos/Garlic toast",
        "name": "Garlic toast",
        "url": "https://recipes.test/recipe/Pratos/Garlic%20toast.html",
    }
    monkeypatch.setattr(config, "PLAN", tmp_path / "plan.json")
    config.PLAN.write_text(
        json.dumps({"exclude": ["Pratos/Garlic toast"], "plan": {"days": [{"main": dish}], "soups": []}})
    )
    assert current_plan.relink("Pratos/Garlic toast", "Pequeno-almoço/Torrada de alho") == 1
    assert (
        (library_dir / "plans" / "w.menu").read_text()
        == "- @./Pequeno-almoço/Torrada de alho{} \\\n- sobras: Torrada de alho \\\n- sobras: Garlic toast rústico\n"
    )
    assert json.loads(config.PLAN.read_text()) == {
        "exclude": ["Pequeno-almoço/Torrada de alho"],
        "plan": {
            "days": [
                {
                    "main": {
                        "source": "library",
                        "id": "Pequeno-almoço/Torrada de alho",
                        "name": "Torrada de alho",
                        "url": "https://recipes.test/recipe/Pequeno-almo%C3%A7o/Torrada%20de%20alho.html",
                    }
                }
            ],
            "soups": [],
        },
    }
