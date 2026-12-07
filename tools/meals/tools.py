"""The household meal planner: an MCP server over the Cooklang recipe library that applies the household rules,
keeps the current plan, and hands groceries to the `cookidoo` program. This file holds its tools and command line."""

import argparse
import asyncio
from datetime import date, timedelta
from typing import Literal, TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from language import NotUnderstood, label
from language import day as parse_day
from recipes import CATEGORIES
from server import Refused, server
from meals import config, current_plan, library, planner, week


mcp, tool = server("meals")


@tool
async def commit_plan() -> str:
    """Save the current plan to the recipe library, where the recipes site shows it with links, put its Cookidoo
    dishes in Cookidoo's My week and its groceries on Cookidoo's shopping list, and return the summary to relay as it
    is. Only when the user says to save or confirm it. A later change to the plan or its recipes needs saving again."""
    async with current_plan.changing_plan():
        state = current_plan.load()
        if not current_plan.shown_lately(state):
            raise ToolError(
                "This plan was not shown in the last hour: call plan_week, relay it, and save only "
                "when the user confirms it."
            )
        state, notes = await week.commit(state)
    return "\n".join([current_plan.summary(state), *notes])


class Wish(TypedDict, total=False):
    day: str
    people: int
    away: bool
    note: str
    recipe: str
    ingredient: str
    protein: Literal["meat", "fish", "vegetarian"]
    max_minutes: int
    difficulty: Literal["easy", "medium", "hard"]
    swap: bool


async def replan(state, keep_mains, keep_soups, exclude, catalog=None):
    """Compose and save a new plan for the state's days, with each day's wish and the week's limit on every day."""
    span = current_plan.plan_span(state)
    soups, mains, planned, notes, recently = catalog or await week.gather(span)
    stored, aliases = state.get("wishes", {}), library.dictionary()
    wishes = {
        d.isoformat(): planner.wish_of(stored.get(d.isoformat(), {}), mains, aliases, state.get("limit")) for d in span
    }
    keep = keep_mains | {iso: library.dish(mains, w["recipe"])["id"] for iso, w in stored.items() if w.get("recipe")}
    keep = {iso: r for iso, r in keep.items() if not wishes.get(iso, {}).get("skip")}
    plan = planner.compose(span, soups, mains, planned, keep, keep_soups, set(exclude), recently, wishes)
    plan["notes"][:0] = notes
    state = {**state, "exclude": sorted(exclude), "plan": plan, "committed": False}
    current_plan.save(state)
    return state


@tool
async def plan_week(
    start: str | None = None, days: int = 7, wishes: list[Wish] | None = None, different: bool = False
) -> str:
    """The week's meal plan, as a table to relay as it is. Without wishes, shows the current plan if there is one for
    these days, saved or shown in the last hour, and makes one otherwise. With wishes, or different, it makes a new one.
    To change the plan afterwards, use adjust_week.

    start: first day, YYYY-MM-DD or the user's "quinta" (default: the current plan's while today is in it, otherwise
    today).
    days: how many days (default 7).
    wishes: what the user wants, with adjust_week's fields, each for a `day` ("quinta", "29/10"), or with no day for the
    whole week: a limit then
    holds every day, and a recipe or food goes on the first free day ("esta semana sem tempo, e algo com salmão").
    different: true for other options: a new plan that avoids every dish of the current one, keeping its wishes.
    """
    async with current_plan.changing_plan():
        current = current_plan.load() if config.PLAN.exists() else None
        if days < 1:
            raise ToolError("days must be 1 or more.")
        if start:
            try:
                first = parse_day(start, current_plan.today(), future=True)
            except NotUnderstood as e:
                raise ToolError(str(e)) from None
        elif current and current_plan.today() in current_plan.plan_span(
            current
        ):  # mid-week, "the plan" is the one being cooked
            first, days = date.fromisoformat(current["start"]), current["days"]
        else:
            first = current_plan.today()
        same = current and (current["start"], current["days"]) == (first.isoformat(), days)
        if (
            same and not wishes and not different and (current.get("committed") or current_plan.shown_lately(current))
        ):  # else a stale draft
            current_plan.save(current)
            return current_plan.summary(current)
        span = [first + timedelta(n) for n in range(days)]
        catalog = await week.gather(span)
        stored, exclude, limit = {}, set(), None
        if same:  # days already eaten stay as they were
            stored = {
                d: w for d, w in current.get("wishes", {}).items() if date.fromisoformat(d) < current_plan.today()
            }
        if different and same:
            stored, limit = current.get("wishes", {}), current.get("limit")
            exclude = set(current["exclude"]) | {
                d["main"]["id"] for d in current["plan"]["days"] if d["main"] and d["fixed"] != "cookidoo"
            }
            exclude |= {b["soup"]["id"] for b in current["plan"]["soups"] if b["soup"]}
        stored, limit = planner.place(wishes or [], span, catalog.planned.keys(), stored, limit, current_plan.today())
        past = (
            {d: r for d, r in planner.kept(current)[0].items() if date.fromisoformat(d) < current_plan.today()}
            if same
            else {}
        )
        shopping = current.get("shopping") if same else None  # replaced on the next send
        state = await replan(
            {
                "start": first.isoformat(),
                "days": days,
                "in_week": current_plan.placed(),
                "shopping": shopping,
                "limit": limit,
                "wishes": stored,
            },
            past,
            {},
            exclude,
            catalog,
        )
    return current_plan.summary(state)


@tool
async def adjust_week(changes: list[Wish]) -> str:
    """Change the current plan as the week unfolds and return the table to relay as it is. Every dish the user has
    seen stays, except on the days a change frees, and earlier wishes stay too. Call it again for each new change.

    changes: each names a `day` as the user or the table says it ("quarta", "qua", "28/10"), or the dish to replace
    ("lasanha"), and any of:
    people: how many eat that day ("temos 6 à mesa"): its dish must serve them, so it leaves fewer leftovers.
    away: true when nobody dines at home ("jantamos fora"), its leftovers then go to the next day. False undoes it.
    note: a day that needs no dish from the planner, in the user's words ("restos do almoço").
    recipe: a dish the user named. ingredient: a food they want, as they say it ("salmão", "salmon", even misspelt).
    protein: "meat", "fish" or "vegetarian". max_minutes, difficulty ("easy", "medium" or "hard", the hardest
    allowed): e.g. "algo rápido" is 30 and "easy".
    swap: true for just another dish. On a day of leftovers, it changes the dish they come from.
    Any other change is about that day itself. Days before today never change.
    """
    async with current_plan.changing_plan():
        state = current_plan.load()
        stored, (mains, soups), exclude = dict(state.get("wishes", {})), planner.kept(state), set(state["exclude"])
        for change in changes:
            if not change.get("day"):
                raise ToolError("Each change needs a day: the one it is about.")
            iso = planner.resolve(state, change["day"])
            if date.fromisoformat(iso) < current_plan.today():
                raise Refused(f"{label(iso)} já passou: só os dias de hoje em diante mudam.")
            day = next(d for d in state["plan"]["days"] if d["date"] == iso)
            about_dish = change.get("swap") or any(k in change for k in planner.DISH)
            if about_dish and day["fixed"] == "cookidoo":
                raise ToolError(
                    f"{label(iso)} is {day['main']['name']}, from Cookidoo's My week: the user changes it there."
                )
            if change.get("swap"):  # another dish: on a day of leftovers, the one they come from
                iso = current_plan.cooked_on(state, iso)
                if current := mains.pop(iso, None):
                    exclude.add(current)
            elif about_dish:
                mains.pop(iso, None)
            else:  # who eats changed: its dish stays only if it still serves them
                serves = (
                    day["main"]
                    and not day["leftover"]
                    and (day["main"]["servings"] or planner.MEAL_SERVINGS)
                    >= change.get("people", day.get("people", planner.MEAL_SERVINGS))
                )
                if not serves or change.get("away") or change.get("note"):
                    mains.pop(iso, None)
            stored[iso] = planner.merged(stored.get(iso, {}), change)
        state = await replan({**state, "wishes": stored}, mains, soups, exclude)
    return current_plan.summary(state)


@tool
async def rate_dish(recipe: str, rating: Literal["liked", "never"] | None) -> str:
    """Remember what the household thinks of a main dish or soup, and return a line to relay as it is.

    recipe: its name as the user says it. rating: "liked" (planned more often), "never" (not planned again),
    or null to forget an earlier rating.
    """
    found = await asyncio.to_thread(library.library)
    dish = library.find(found["main"] + found["soup"], recipe)
    await asyncio.to_thread(library.retag, config.LIBRARY / f"{dish['id']}.cook", rating)
    return {
        "liked": f"Anotado: {dish['name']} entra mais vezes nos planos.",
        "never": f"Anotado: {dish['name']} não volta a ser planeado.",
        None: f"Anotado: {dish['name']} volta ao normal.",
    }[rating]


@tool
async def swap_soup(day: str) -> str:
    """Change the soup that covers a day of the current plan and return the updated summary to relay as it is.

    day: any day the soup covers, e.g. "quinta", "29/10" or "2026-10-29".
    """
    async with current_plan.changing_plan():
        state = current_plan.load()
        iso = planner.resolve(state, day)
        block = next(b for b in state["plan"]["soups"] if b["start"] <= iso <= b["end"])
        mains, soups = planner.kept(state, skip_soup=block["start"])
        exclude = set(state["exclude"]) | ({block["soup"]["id"]} if block["soup"] else set())
        state = await replan(state, mains, soups, exclude)
    return current_plan.summary(state)


@tool
async def find_recipes(
    words: str,
    folder: Literal[CATEGORIES] | None = None,
    max_minutes: int | None = None,
    difficulty: Literal["easy", "medium", "hard"] | None = None,
    protein: Literal["meat", "fish", "vegetarian"] | None = None,
) -> str:
    """The library's recipes whose name or ingredients hold every word given: a food in any form or language
    config/aisle.conf knows (salmon, salmões and salmão alike), or a word of the name. Pass the user's words as they
    said them: a misspelt word is corrected to the closest one, and the reply says so. When no recipe holds them all,
    for a description such as "algo leve com grão", returns the closest ones instead and says so. Returns their paths,
    for read_recipe, each with its page's link to give the user as is, those named so first.

    folder: one folder to look in, e.g. "Sopas" or "Acompanhamentos".
    max_minutes, difficulty, protein: what every recipe must meet, e.g. protein "vegetarian" for "sem carne nem peixe".
    the words never carry these."""
    limit = planner.check(max_minutes, difficulty)

    def scan():
        every = [d for f in ([folder] if folder else sorted(CATEGORIES)) for d in library.recipes_in(f)[0]]
        return [d for d in every if planner.within(d, limit) and protein in (None, d["protein"])]

    def matching(query):
        hits = [
            (not library.holds({**d, "ingredients": []}, query, known), d["id"])
            for d in candidates
            if library.holds(d, query, known)
        ]
        return [ident for _, ident in sorted(hits)]

    known, candidates = library.dictionary(), await asyncio.to_thread(scan)
    found, note = matching(words), ""
    if not found and (fixed := library.corrected(words, known, candidates)):
        found, note = matching(fixed), f"Sem {words!r}, com {fixed!r}: "
    close = None if found else await asyncio.to_thread(library.closest, words, candidates)
    if close:
        found, note = close, f"Nenhuma com todas as palavras de {words!r}. As mais próximas: "
    if not found:
        asked = ", ".join(filter(None, [limit and planner.described(limit), protein and library.PROTEINS[protein]]))
        offline = " A procura por descrição não está disponível agora." if close is None else ""
        return (
            f"Nenhuma receita com {words!r}"
            + (f" em {folder}" if folder else "")
            + (f" ({asked})" if asked else "")
            + "."
            + offline
        )
    return "\n".join(
        [
            f"{note}{len(found)} receita(s):",
            *(f"{ident}: {library.page(ident)}" for ident in found[:40]),
            *(["…"] if len(found) > 40 else []),
        ]
    )


@tool
async def groceries_preview() -> str:
    """What committing the current plan puts on Cookidoo's shopping list, as tables to show the user exactly as
    they are."""
    cookidoo_recipes, items = await asyncio.to_thread(week.groceries, current_plan.load())
    rows = ["| Cookidoo | |", "|---|---|"]
    rows += [f"| Lista de compras | ingredientes de {current_plan.link(r)} |" for r in cookidoo_recipes]
    if len(rows) == 2:
        rows.append("| - | nada |")
    rows += ["", "| Artigo | Quantidade |", "|---|---|", *(f"| {name} | {qty} |" for name, qty in items)]
    return "\n".join(rows)


@tool
async def sync_cookidoo() -> str:
    """Copy the household's Cookidoo collection into the recipe library, so new Cookidoo recipes can be planned.
    Cookidoo itself is only read. Safe to run any time, and it also runs daily."""
    return "\n".join(["Cookidoo sincronizado:", *(f"- {line}" for line in await week.cookidoo("sync"))])


async def preview(start, days):
    first = date.fromisoformat(start) if start else current_plan.today()
    span = [first + timedelta(n) for n in range(days)]
    soups, mains, planned, notes, recently = await week.gather(span)
    plan = planner.compose(span, soups, mains, planned, {}, {}, set(), recently)
    plan["notes"][:0] = notes
    return current_plan.summary({"start": first.isoformat(), "plan": plan})


def main():
    p = argparse.ArgumentParser(prog="meals", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="the MCP server, over stdio")
    c = sub.add_parser("propose", help="print a fresh plan, without touching the agent's current one")
    c.add_argument("--start")
    c.add_argument("--days", type=int, default=7)
    r = sub.add_parser(
        "relink", help="point the plans at a recipe that moved, and print how many saved plans changed (drafts runs it)"
    )
    r.add_argument("old")
    r.add_argument("new")
    args = p.parse_args()
    match args.command:
        case "serve":
            mcp.run()
        case "propose":
            print(asyncio.run(preview(args.start, args.days)))
        case "relink":
            print(current_plan.relink(args.old, args.new))


if __name__ == "__main__":
    main()
