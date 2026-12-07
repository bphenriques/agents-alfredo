import asyncio
import json
import sys
from datetime import date

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

import cookidoo.config
import cookidoo.library
from cookidoo.conftest import LASANHA
from meals import config, current_plan, library, planner, tools

from .conftest import (
    BIG,
    MAINS,
    WED,
    WEEK,
    adjusted_week,
    cooked,
    kept,
    mains_of,
    page,
    plan,
    plan_orders,
    recipe,
    today,
)


def test_no_two_hard_dishes_in_a_row():
    mains = [
        recipe("meat-hard", "meat", "hard"),
        recipe("fish-hard", "fish", "hard"),
        recipe("meat", "meat"),
        recipe("fish", "fish"),
    ]
    p = plan(span=WEEK[:4], mains=mains)
    assert not any(a["difficulty"] == b["difficulty"] == "hard" for a, b in zip(mains_of(p), mains_of(p)[1:]))


def test_swap_changes_only_that_day():
    p = plan()
    mains, soups = kept(p, WED)
    q = plan(keep_mains=mains, keep_soups=soups, exclude=[next(d["main"]["id"] for d in p["days"] if d["date"] == WED)])
    changed = [a["date"] for a, b in zip(p["days"], q["days"]) if a["main"]["id"] != b["main"]["id"]]
    assert changed == [WED]
    assert p["soups"] == q["soups"]


def test_forced_protein_wins_with_a_note():
    p = plan()
    mains, soups = kept(p, WED)
    neighbour = next(d["main"]["protein"] for d in p["days"] if d["date"] == "2026-10-27")
    q = plan(keep_mains=mains, keep_soups=soups, wishes={WED: {"protein": neighbour}})
    assert next(d["main"]["protein"] for d in q["days"] if d["date"] == WED) == neighbour
    assert q["notes"]


def test_different_shares_nothing():
    p = plan()
    q = plan(exclude=[m["id"] for m in mains_of(p)] + [b["soup"]["id"] for b in p["soups"]])
    assert not {m["id"] for m in mains_of(p) if m} & {m["id"] for m in mains_of(q) if m}


def test_never_is_not_planned_and_liked_comes_first():
    mains = [recipe(f"meat{n}", "meat") for n in range(3)] + [recipe(f"fish{n}", "fish") for n in range(3)]
    mains = [{**r, "rating": "never" if r["id"] == "meat0" else "liked" if r["id"] == "fish2" else None} for r in mains]
    p = plan(span=WEEK[:4], mains=mains)
    assert "meat0" not in {m["id"] for m in mains_of(p)} and "fish2" in {m["id"] for m in mains_of(p)}


def test_a_gathering_dish_is_planned_only_when_named():
    mains = [{**r, "gathering": r["id"] == "fish0"} for r in MAINS]
    assert "fish0" not in {m["id"] for m in mains_of(plan(mains=mains))}
    assert (
        next(d["main"]["id"] for d in plan(mains=mains, keep_mains={WED: "fish0"})["days"] if d["date"] == WED)
        == "fish0"
    )


def test_plan_week_shows_the_current_plan_instead_of_replanning():
    p = plan()
    current_plan.save({"start": "2026-10-26", "days": 7, "exclude": [], "plan": p})
    assert asyncio.run(tools.plan_week("2026-10-26", 7)) == current_plan.summary(
        current_plan.load()
    )  # no Cookidoo needed, so nothing was regenerated


def test_rating_a_dish_tags_it_and_keeps_its_other_tags(library_dir):
    path = library_dir / "Pratos" / "Frango assado.cook"
    assert asyncio.run(tools.rate_dish("frango", "never")) == "Anotado: Frango assado não volta a ser planeado."
    assert library.read(path)["metadata"]["map"]["tags"] == ["forno", "nunca"]
    asyncio.run(tools.rate_dish("frango", None))
    assert library.read(path)["metadata"]["map"]["tags"] == ["forno"]


def test_a_frontmatter_that_cannot_be_rewritten_is_left_alone(library_dir):
    path = library_dir / "Pratos" / "Frango assado.cook"
    path.write_text("---\nservings: 4\ntags:\n  - forno\n---\n\n@frango{1%kg}.\n\nAssar.\n")
    before = path.read_text()
    with pytest.raises(ToolError):
        asyncio.run(tools.rate_dish("frango", "liked"))
    assert path.read_text() == before


def test_commit_sends_the_groceries_once(library_dir, fake_cookidoo):
    cookidoo.library.apply([LASANHA], {})
    found = library.library()
    current_plan.save(
        {
            "start": "2026-10-27",
            "days": 5,
            "exclude": [],
            "plan": planner.compose(WEEK[1:6], found["soup"], found["main"], {}, {}, {}, set()),
        }
    )
    assert "Na lista de compras do Cookidoo: ingredientes de 1 receita(s)" in asyncio.run(tools.commit_plan())
    cooked_on = next(
        d["date"] for d in current_plan.load()["plan"]["days"] if d["main"]["cookidoo_id"] and not d["leftover"]
    )
    assert plan_orders(fake_cookidoo) == [{"add": [[cooked_on, "r20307"]], "remove": []}]  # and so fills My week
    order = json.loads(fake_cookidoo[1].read_text())
    assert (
        order["recipes"] == ["r20307"]
        and order["items"]
        and not any("atum" in i for i in order["items"])
        and order["sent"] is None
    )
    asyncio.run(tools.commit_plan())
    assert json.loads(fake_cookidoo[1].read_text()) == order  # nothing changed, so nothing was sent again
    frango = library_dir / "Pratos" / "Frango assado.cook"
    frango.write_text(frango.read_text().replace("{1%kg}", "{2%kg}"))
    asyncio.run(tools.commit_plan())  # a recipe changed after sending: the earlier send is replaced
    resent = json.loads(fake_cookidoo[1].read_text())
    assert (
        resent["sent"] == {"recipes": ["r20307"], "items": ["i1"], "texts": order["items"]}
        and resent["items"] != order["items"]
    )


def test_commit_puts_cookidoo_dishes_in_my_week_and_a_later_commit_takes_out_only_its_own(library_dir, fake_cookidoo):
    cookidoo.library.apply([LASANHA], {})
    found = library.library()
    lasanha = next(r for r in found["main"] if r["cookidoo_id"])
    current_plan.save(
        {
            "start": "2026-10-27",
            "days": 3,
            "exclude": [],
            "in_week": [["2026-10-01", "r1"], ["2999-01-01", "r2"]],
            "plan": planner.compose(WEEK[1:4], found["soup"], [lasanha], {}, {}, {}, set()),
        }
    )
    assert "No My week: 1 prato(s) do Cookidoo." in asyncio.run(tools.commit_plan())
    assert current_plan.load()["in_week"] == [
        ["2999-01-01", "r2"],
        ["2026-10-27", "r20307"],
    ]  # a past day is forgotten, another week kept
    current_plan.save(
        {
            **current_plan.load(),
            "plan": planner.compose(
                WEEK[1:4], found["soup"], [r for r in found["main"] if not r["cookidoo_id"]], {}, {}, {}, set()
            ),
        }
    )
    asyncio.run(tools.commit_plan())
    assert plan_orders(fake_cookidoo)[-1] == {"add": [], "remove": [["2026-10-27", "r20307"]]}
    assert current_plan.load()["in_week"] == [["2999-01-01", "r2"]]


def test_commit_without_cookidoo_still_saves_and_says_so(library_dir, fake_cookidoo):
    cookidoo.library.apply([LASANHA], {})
    found = library.library()
    current_plan.save(
        {
            "start": "2026-10-27",
            "days": 3,
            "exclude": [],
            "plan": planner.compose(WEEK[1:4], found["soup"], found["main"], {}, {}, {}, set()),
        }
    )
    (fake_cookidoo[0] / "fail").touch()
    said = asyncio.run(tools.commit_plan())
    assert "O My week não foi atualizado" in said and "A lista de compras não foi atualizada" in said
    assert (
        current_plan.load()["committed"]
        and "in_week" not in current_plan.load()
        and not current_plan.load().get("shopping")
    )


def test_commit_writes_the_menu_and_only_committed_plans_of_the_last_two_weeks_count(library_dir, fake_cookidoo):
    found = library.library()
    current_plan.save(
        {
            "start": "2026-10-26",
            "days": 2,
            "exclude": [],
            "committed": False,
            "plan": planner.compose(WEEK[:2], found["soup"], found["main"], {}, {}, {}, set()),
        }
    )
    assert not (library_dir / "plans").exists()  # a draft writes nothing
    assert "Plano guardado: https://recipes.test/menu/plans/2026-10-26.html" in asyncio.run(tools.commit_plan())
    assert (library_dir / "plans" / "2026-10-26.menu").exists() and current_plan.load()["committed"]
    (library_dir / "plans" / "2026-10-05.menu").write_text("Jantar: \\\n- @./Old dish{}\n")  # three weeks before
    assert library.recent(date(2026, 11, 2)) == {
        m["id"] for m in [*cooked(current_plan.load()["plan"]), current_plan.load()["plan"]["soups"][0]["soup"]]
    }
    assert library.recent(date(2026, 10, 26)) == set()  # its own week does not count


def test_find_recipes_corrects_a_typo_and_says_so(library_dir):
    (library_dir / "Pratos" / "Esparguete à bolonhesa.cook").write_text(
        "---\nservings: 4\n---\n\n@esparguete{500%g}.\n\nCozer.\n"
    )
    assert asyncio.run(
        tools.find_recipes("esparguette")
    ) == "Sem 'esparguette', com 'esparguete': 1 receita(s):\n" + page("Pratos/Esparguete à bolonhesa")


def test_find_recipes_lists_those_named_first(library_dir):
    (library_dir / "Pratos" / "Salmão no forno.cook").write_text(
        "---\nservings: 2\n---\n\n@salmão{2%lombos}.\n\nAssar.\n"
    )
    (library_dir / "Sopas" / "Sopa de peixe.cook").write_text(
        "---\nservings: 4\n---\n\n@salmon{200%g}, @alho{1%dentes}.\n\nCozer.\n"
    )
    (library_dir / "config").mkdir()
    (library_dir / "config" / "aisle.conf").write_text("[peixaria]\nsalmão|salmon|salmões\n")
    assert asyncio.run(tools.find_recipes("salmões")) == "2 receita(s):\n" + page(
        "Pratos/Salmão no forno"
    ) + "\n" + page("Sopas/Sopa de peixe")
    assert asyncio.run(tools.find_recipes("salmão", "Sopas")) == "1 receita(s):\n" + page("Sopas/Sopa de peixe")
    assert (
        asyncio.run(tools.find_recipes("lagosta"))
        == "Nenhuma receita com 'lagosta'. A procura por descrição não está disponível agora."
    )  # the reranker is offline here


def test_a_description_returns_the_closest_recipes_and_says_so(library_dir, reranker):
    _, scores = reranker
    scores |= {"Sopa de legumes": 0.9, "Frango assado": 0.6, "Bolo de iogurte": 0.2}  # the cake is below the bar
    assert asyncio.run(tools.find_recipes("algo leve")) == (
        "Nenhuma com todas as palavras de 'algo leve'. As mais próximas: 2 receita(s):\n"
        + page("Sopas/Sopa de legumes")
        + "\n"
        + page("Pratos/Frango assado")
    )


def test_words_that_match_never_reach_the_reranker(library_dir, reranker):
    seen, _ = reranker
    assert asyncio.run(tools.find_recipes("frango")) == "1 receita(s):\n" + page("Pratos/Frango assado")
    assert seen == []


def test_limits_and_protein_apply_to_every_recipe(library_dir, reranker):
    seen, scores = reranker
    scores |= {"Frango assado": 0.9, "Bacalhau com natas": 0.9, "Sopa de legumes": 0.9}
    assert asyncio.run(tools.find_recipes("alho", protein="fish")) == "1 receita(s):\n" + page(
        "Pratos/Bacalhau com natas"
    )
    assert asyncio.run(tools.find_recipes("jantar quente", max_minutes=50, protein="vegetarian")).endswith(
        page("Sopas/Sopa de legumes")
    )
    assert [d.split(" (")[0] for d in seen] == [
        "Bolo de iogurte",
        "Sopa de legumes",
    ]  # the 60-minute chicken was never sent
    assert seen[1] == "Sopa de legumes (Sopas). 40 min. Dificuldade: easy. Ingredientes: cenoura, alho."


def test_no_reranker_means_nothing_found(library_dir):
    assert (
        asyncio.run(tools.find_recipes("algo leve", max_minutes=20, protein="vegetarian"))
        == "Nenhuma receita com 'algo leve' (até 20 min, vegetariano)."
    )


def test_a_change_for_an_ingredient_picks_a_main_with_it(library_dir, fake_cookidoo, monday):
    (library_dir / "Pratos" / "Salmão no forno.cook").write_text(
        "---\nservings: 2\ntime: 30\ndifficulty: easy\n---\n\n@salmão{2%lombos}.\n\nAssar.\n"
    )
    found = library.library()
    others = [r for r in found["main"] if r["name"] != "Salmão no forno"]
    current_plan.save(
        {
            "start": "2026-10-26",
            "days": 3,
            "exclude": [],
            "plan": planner.compose(WEEK[:3], found["soup"], others, {}, {}, {}, set()),
        }
    )
    (library_dir / "config").mkdir()
    (library_dir / "config" / "aisle.conf").write_text("[peixaria]\nsalmão|salmon\n")
    said = asyncio.run(tools.adjust_week([{"day": "2026-10-27", "ingredient": "Salmon"}]))  # Monday is My week's
    assert "| ter 27/10 | Salmão no forno |" in said
    with pytest.raises(ToolError, match="from Cookidoo's My week"):
        asyncio.run(tools.adjust_week([{"day": "seg", "ingredient": "salmão"}]))
    with pytest.raises(ToolError, match="No main dish with 'lagosta'"):
        asyncio.run(tools.adjust_week([{"day": "2026-10-28", "ingredient": "lagosta"}]))


def test_a_draft_nobody_saw_lately_is_planned_afresh(library_dir, fake_cookidoo):
    current_plan.save({"start": "2026-10-26", "days": 3, "exclude": [], "plan": plan(span=WEEK[:3])})
    state = current_plan.load()
    config.PLAN.write_text(json.dumps({**state, "shown": "2026-10-20T10:00:00"}))
    asyncio.run(tools.plan_week("2026-10-26", 3))
    old = {d["main"]["id"] for d in state["plan"]["days"] if d["main"]}
    assert not old & {
        d["main"]["id"] for d in current_plan.load()["plan"]["days"] if d["main"]
    }  # the library's dishes, not the old draft's


def test_a_recipe_outside_pratos_says_how_to_plan_it(library_dir, fake_cookidoo, monday):
    found = library.library()
    current_plan.save(
        {
            "start": "2026-10-26",
            "days": 3,
            "exclude": [],
            "plan": planner.compose(WEEK[:3], found["soup"], found["main"], {}, {}, {}, set()),
        }
    )
    (library_dir / "Bases").mkdir()
    (library_dir / "Bases" / "Folhado de pato.cook").write_text(
        "---\nservings: 6\ntime: 30\n---\n\n@folhado de pato{2}.\n"
    )
    with pytest.raises(ToolError, match="into Pratos/"):
        asyncio.run(tools.adjust_week([{"day": "4f", "recipe": "Folhado de pato"}]))


def test_a_week_limit_is_kept_by_a_different_plan_and_shown(library_dir, fake_cookidoo):
    said = asyncio.run(tools.plan_week("2026-10-26", 3, wishes=[{"max_minutes": 60}]))
    assert current_plan.load()["limit"] == {"max_minutes": 60} and "Pratos: até 60 min." in said
    asyncio.run(tools.plan_week("2026-10-26", 3, different=True))
    assert current_plan.load()["limit"] == {"max_minutes": 60}


def test_a_plan_not_shown_lately_is_not_saved(library_dir, fake_cookidoo):
    found = library.library()
    current_plan.save(
        {
            "start": "2026-10-27",
            "days": 5,
            "exclude": [],
            "plan": planner.compose(WEEK[1:6], found["soup"], found["main"], {}, {}, {}, set()),
        }
    )
    config.PLAN.write_text(json.dumps(current_plan.load() | {"shown": "2026-10-20T09:00:00"}))
    with pytest.raises(ToolError, match="not shown in the last hour"):
        asyncio.run(tools.commit_plan())
    asyncio.run(tools.plan_week("2026-10-27", 5))
    assert "Plano guardado" in asyncio.run(tools.commit_plan())


def test_a_tool_error_reaches_the_model_with_its_reason(library_dir, fake_cookidoo):
    with pytest.raises(ToolError, match="There is no plan yet") as raised:
        asyncio.run(tools.mcp.call_tool("adjust_week", {"changes": [{"day": "qua"}]}))
    assert not isinstance(raised.value, UnexpectedToolError)  # mcp hides the text of any other exception


def test_showing_the_plan_mid_week_keeps_the_one_being_cooked(library_dir, fake_cookidoo, monkeypatch):
    asyncio.run(tools.plan_week("2026-10-26", 7))
    before = current_plan.load()

    class Wednesday(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 28)

    today(monkeypatch, Wednesday)
    asyncio.run(tools.plan_week())
    assert current_plan.load() == before


def test_guests_get_a_dish_that_serves_them_and_eat_its_leftovers():
    p = plan(span=WEEK[:3], mains=BIG, wishes={WED: {"people": 6}})
    wed = next(d for d in p["days"] if d["date"] == WED)
    assert wed["main"]["id"] == "party" and not wed["leftover"] and wed["people"] == 6  # 6 servings, all eaten that day


def test_a_day_out_needs_no_dinner_and_its_leftovers_wait_for_the_next():
    p = plan(span=WEEK[:3], mains=BIG, wishes={"2026-10-27": {"skip": "fora"}})
    days = p["days"]
    assert days[1]["main"] is None and days[1]["note"] == "fora"
    assert days[2]["leftover"] and days[2]["main"] == days[0]["main"]  # Monday's 4 servings: Monday, then Wednesday


def test_a_dish_feeds_at_most_three_days_after_it_is_cooked():
    p = plan(span=WEEK[:5], mains=[recipe("huge", "meat", servings=20)] + MAINS, keep_mains={"2026-10-26": "huge"})
    assert [d["leftover"] for d in p["days"]] == [False, True, True, True, False]


def test_adjusting_a_day_keeps_the_others(library_dir, fake_cookidoo, monday):
    before, said, after = adjusted_week([{"day": "qui", "note": "restos do almoço"}])
    assert "| qui 29/10 | restos do almoço |" in said and after["wishes"] == {
        "2026-10-29": {"note": "restos do almoço"}
    }
    assert [d["main"] for d in after["plan"]["days"][:2]] == [d["main"] for d in before["days"][:2]]


def test_changes_add_up_and_eating_out_can_be_undone(library_dir, fake_cookidoo, monday):
    adjusted_week([{"day": "ter", "away": True}])
    asyncio.run(tools.adjust_week([{"day": "qua", "people": 4}]))
    assert current_plan.load()["wishes"] == {"2026-10-27": {"away": True}, "2026-10-28": {"people": 4}}
    said = asyncio.run(tools.adjust_week([{"day": "ter", "away": False}]))
    assert "| ter 27/10 | fora |" not in said and current_plan.load()["wishes"]["2026-10-27"] == {}


def test_a_day_that_has_passed_does_not_change(library_dir, fake_cookidoo, monkeypatch):
    class Wednesday(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 28)

    today(monkeypatch, Wednesday)
    before, said, after = adjusted_week([{"day": "ter", "swap": True}])
    assert said == "ter 27/10 já passou: só os dias de hoje em diante mudam." and after["plan"] == before


def test_a_new_plan_keeps_the_days_already_eaten(library_dir, fake_cookidoo, monday, monkeypatch):
    adjusted_week([{"day": "ter", "away": True}])

    class Wednesday(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 28)

    today(monkeypatch, Wednesday)
    said = asyncio.run(tools.plan_week("2026-10-27", 3, wishes=[{"day": "qui", "protein": "fish"}]))
    assert "| ter 27/10 | fora |" in said and current_plan.load()["wishes"]["2026-10-27"] == {"away": True}


def test_a_wish_without_a_day_goes_on_the_first_free_one(library_dir, fake_cookidoo, monday):
    (library_dir / "Pratos" / "Salmão no forno.cook").write_text(
        "---\nservings: 2\ntime: 30\ndifficulty: easy\n---\n\n@salmão{2%lombos}.\n\nAssar.\n"
    )
    said = asyncio.run(tools.plan_week("2026-10-26", 3, wishes=[{"ingredient": "salmão"}, {"max_minutes": 90}]))
    assert "| ter 27/10 | Salmão no forno |" in said and current_plan.load()["limit"] == {
        "max_minutes": 90
    }  # Monday is My week's


def test_the_server_starts_and_offers_its_tools():
    async def tools():
        server = StdioServerParameters(command=sys.executable, args=["-m", "meals.tools", "serve"])
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return {t.name for t in (await session.list_tools()).tools}

    assert asyncio.run(tools()) == {
        "plan_week",
        "adjust_week",
        "commit_plan",
        "swap_soup",
        "rate_dish",
        "find_recipes",
        "groceries_preview",
        "sync_cookidoo",
    }


def test_a_recipe_without_tags_gets_its_first_rating(library_dir):
    path = library_dir / "Sopas" / "Sopa de legumes.cook"
    asyncio.run(tools.rate_dish("sopa de legumes", None))  # nothing to clear
    assert "tags" not in path.read_text()
    assert (
        asyncio.run(tools.rate_dish("sopa de legumes", "liked"))
        == "Anotado: Sopa de legumes entra mais vezes nos planos."
    )
    assert library.read(path)["metadata"]["map"]["tags"] == ["favorita"]


def test_plan_week_takes_the_users_words_for_its_first_day(library_dir, fake_cookidoo, monday):
    assert "| qua 28/10 |" in asyncio.run(tools.plan_week("quarta", 1))
    with pytest.raises(ToolError, match="is not a day"):
        asyncio.run(tools.plan_week("um dia destes"))
    with pytest.raises(ToolError, match="1 or more"):
        asyncio.run(tools.plan_week(days=0))
