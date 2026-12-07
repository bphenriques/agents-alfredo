"""The bridge to Cookidoo: what My week holds, and committing a plan and its groceries there."""

import asyncio
import json
import re
import subprocess
from typing import NamedTuple

from mcp.server.mcpserver.exceptions import ToolError
from recipes import COOK
from meals import config, current_plan, library


COOKIDOO_TIMEOUT = 120  # seconds: a hung network must not hang the chat


async def cookidoo(*args, order=None):
    """Run the cookidoo program and return its JSON. Its one-line error becomes the exception."""
    try:
        done = await asyncio.to_thread(
            subprocess.run,
            [config.COOKIDOO, *args],
            input=order and json.dumps(order),
            capture_output=True,
            text=True,
            timeout=COOKIDOO_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise ToolError(f"cookidoo {args[0]}: no answer from Cookidoo in {COOKIDOO_TIMEOUT} s") from None
    if done.returncode:
        raise ToolError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else f"cookidoo {args[0]} failed")
    return json.loads(done.stdout)


class Catalog(NamedTuple):
    soups: list
    mains: list
    planned: dict  # what My week holds, by day
    notes: list
    recent: set


async def gather(span):
    """The soups and mains to choose from (the library alone), what the user's My week already holds for each day of
    the span, and notes: a file left out, or Cookidoo unreachable (the plan is still made, without My week)."""
    found = await asyncio.to_thread(library.library)
    known = {r["cookidoo_id"]: r for r in found["soup"] + found["main"] if r["cookidoo_id"]}
    notes = [f"A receita {name} não pôde ser lida e ficou de fora." for name in found["broken"]]
    planned, ours = {}, current_plan.placed()
    try:
        for day, recipes in (await cookidoo("week", span[0].isoformat(), str(len(span)))).items():
            theirs = [
                r for r in recipes if [day, r["id"]] not in ours
            ]  # what a commit put there is the plan, not a fixed day
            if not theirs:
                continue
            r = theirs[0]
            planned[day] = known.get(r["id"]) or {
                "source": "cookidoo",
                "id": r["id"],
                "cookidoo_id": r["id"],
                "name": r["name"],
                "url": r["url"],
                "protein": "unknown",
                "minutes": None,
                "difficulty": None,
                "servings": None,
            }
    except ToolError as e:
        notes.append(f"Sem acesso ao Cookidoo ({e}): o plano não tem em conta o My week.")
    return Catalog(found["soup"], found["main"], planned, notes, library.recent(span[0]))


def my_week_dishes(state):
    """[date, Cookidoo id] for each Cookidoo dish the plan cooks on a day the user's My week left free."""
    return [
        [d["date"], d["main"]["cookidoo_id"]]
        for d in state["plan"]["days"]
        if d["main"] and d["main"]["cookidoo_id"] and d["fixed"] != "cookidoo" and not d.get("leftover")
    ]


async def commit(state):
    """Save the plan to the library, put its Cookidoo dishes in My week and its groceries on the shopping list,
    replacing what an earlier commit put in either. `in_week` and `shopping` hold what commits put there, so the
    user's own entries are never touched. Returns the saved state and the lines for the user."""
    cookidoo_recipes, items = await asyncio.to_thread(groceries, state)  # first: a failure here changes nothing
    span = {d.isoformat() for d in current_plan.plan_span(state)}
    ours, want = state.get("in_week", []), my_week_dishes(state)
    stale = [p for p in ours if p[0] in span and p not in want]
    state, notes = {**state, "committed": True}, []
    current_plan.write_menu(state)
    if want or stale:
        try:
            await cookidoo("plan", order={"add": want, "remove": stale})
            today = current_plan.today().isoformat()
            state["in_week"] = [p for p in ours if p[0] not in span and p[0] >= today] + want
            notes += [f"No My week: {len(want)} prato(s) do Cookidoo."] if want else []
        except ToolError as e:
            notes.append(f"O My week não foi atualizado ({e}): guarda de novo para tentar outra vez.")
    order = {
        "recipes": [r["cookidoo_id"] for r in cookidoo_recipes],
        "items": [f"{name} {qty}".strip() for name, qty in items],
    }
    sent = state.get("shopping")
    try:
        if not sent or (sent["recipes"], sent["texts"]) != (order["recipes"], order["items"]):
            done = await cookidoo("send", order={**order, "sent": sent})
            state["shopping"] = {**done, "texts": order["items"]}
        notes.append(
            f"Na lista de compras do Cookidoo: ingredientes de {len(cookidoo_recipes)} receita(s) do Cookidoo "
            f"e {len(items)} artigo(s)."
        )
    except ToolError as e:
        notes.append(f"A lista de compras não foi atualizada ({e}): guarda de novo para tentar outra vez.")
    current_plan.save(state)
    return state, notes


def groceries(state):
    """What the current plan sends to Cookidoo's shopping list: its Cookidoo copies as recipes (with Cookidoo's own
    ingredients), and one combined free-text list for the rest. Days already in the user's My week are skipped."""
    plan = state["plan"]
    cooked = [d["main"] for d in plan["days"] if d["main"] and d["fixed"] != "cookidoo" and not d.get("leftover")]
    recipes = cooked + [b["soup"] for b in plan["soups"] if b["soup"]]
    cookidoo_recipes = [r for r in recipes if r["cookidoo_id"]]
    paths = [str(config.LIBRARY / f"{r['id']}.cook") for r in recipes if not r["cookidoo_id"]]
    # from the library, cook reads its config/: aisle.conf merges an ingredient's other names, pantry.conf drops staples
    try:
        out = (
            subprocess.run(
                [COOK, "shopping-list", "--plain", *paths],
                cwd=config.LIBRARY,
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            if paths
            else ""
        )
    except subprocess.CalledProcessError as e:
        raise ToolError(f"cook shopping-list: {e.stderr.strip() or e}") from None
    # cook pads the name column, so two or more spaces separate the name from its quantity
    items = [(*re.split(r"\s{2,}", line.strip(), maxsplit=1), "")[:2] for line in out.splitlines() if line.strip()]
    return cookidoo_recipes, items
