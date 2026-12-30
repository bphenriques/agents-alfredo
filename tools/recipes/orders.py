"""Orders to Cookidoo, through the cookidoo program: dishes for My week and their groceries for the shopping list."""

import asyncio
import json
import re
import subprocess
from datetime import date

from mcp.server.mcpserver.exceptions import ToolError
from cookbook import COOK, read
from language import NotUnderstood, label, plain
from language import day as parse_day
from server import Refused
from recipes import config


# seconds: a hung network must not hang the chat. sync fetches every photo, and hermes cuts a call at 300 s.
COOKIDOO_TIMEOUT = {"add": 120, "sync": 280}


def today():
    return date.today()


async def cookidoo(*args, order=None):
    """Run the cookidoo program and return its JSON. Its one-line error becomes the exception."""
    try:
        done = await asyncio.to_thread(
            subprocess.run,
            [config.COOKIDOO, *args],
            input=order and json.dumps(order),
            capture_output=True,
            text=True,
            timeout=COOKIDOO_TIMEOUT[args[0]],
        )
    except subprocess.TimeoutExpired:
        raise ToolError(f"cookidoo {args[0]}: no answer from Cookidoo in {COOKIDOO_TIMEOUT[args[0]]} s") from None
    if done.returncode:
        raise ToolError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else f"cookidoo {args[0]} failed")
    return json.loads(done.stdout)


def recipe(name):
    """The library file of a recipe: its path as find_recipes gives it, or a name only one recipe has."""
    path = config.LIBRARY / f"{name}.cook"
    if not path.resolve().is_relative_to(config.LIBRARY.resolve()):
        raise ToolError(f"{name!r} is not in the recipe library: call find_recipes and pass the path it gives.")
    if path.is_file():
        return path
    found = [f for f in sorted(config.LIBRARY.glob("*/*.cook")) if plain(f.stem) == plain(name)]
    if len(found) != 1:
        raise ToolError(f"{len(found)} recipes are called {name!r}: call find_recipes and pass the path it gives.")
    return found[0]


def day(text):
    """The ISO date of the user's day, today or later."""
    try:
        found = parse_day(text, today(), future=True)
    except NotUnderstood as e:
        raise ToolError(str(e)) from None
    if found < today():
        raise Refused(f"{label(found)} já passou.")
    return found.isoformat()


def groceries(paths):
    """The shopping list of library recipes as "name quantity" lines. cook reads the library's config/: aisle.conf
    merges an ingredient's other names, pantry.conf drops staples."""
    if not paths:
        return []
    try:
        out = subprocess.run(
            [COOK, "shopping-list", "--plain", *map(str, paths)],
            cwd=config.LIBRARY,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except subprocess.CalledProcessError as e:
        raise ToolError(f"cook shopping-list: {e.stderr.strip() or e}") from None
    # cook pads the name column, so two or more spaces separate the name from its quantity
    return [" ".join(re.split(r"\s{2,}", line.strip(), maxsplit=1)) for line in out.splitlines() if line.strip()]


async def add(dishes):
    """Put each Cookidoo dish on its day in My week, and every dish's groceries on the shopping list. Returns the
    lines for the user."""
    planned = []
    for d in dishes:
        path = recipe(d["recipe"])
        cookidoo_id = (await asyncio.to_thread(read, path))["metadata"]["map"].get("cookidoo")
        planned.append((path.stem, path, cookidoo_id, d.get("day") and day(d["day"])))
    week = [[iso, cid] for _, _, cid, iso in planned if cid and iso]
    recipes = [cid for _, _, cid, _ in planned if cid]
    ours = [(name, path) for name, path, cid, _ in planned if not cid]
    items = await asyncio.to_thread(groceries, [path for _, path in ours])
    added = await cookidoo("add", order={"week": week, "recipes": recipes, "items": items})

    lines = []
    if week:
        on = ", ".join(f"{name} na {label(iso)}" for name, _, cid, iso in planned if cid and iso)
        lines.append(f"No My week: {on}.")
    if recipes:
        theirs = ", ".join(name for name, _, cid, _ in planned if cid)
        lines.append(f"Na lista de compras: ingredientes de {theirs}.")
    if ours:
        mine = ", ".join(name for name, _ in ours)
        lines.append(f"Na lista de compras: {len(items)} artigo(s) de {mine}.")
    if away := [name for name, _, cid, iso in planned if iso and not cid]:
        lines.append(f"Só as receitas do Cookidoo vão para o My week: {', '.join(away)} não.")
    already = {
        "prato(s) no My week": len(week) - added["week"],
        "receita(s) na lista": len(set(recipes)) - added["recipes"],
        "artigo(s) na lista": len(set(items)) - added["items"],
    }
    if any(already.values()):
        lines.append("Já lá estavam: " + ", ".join(f"{n} {what}" for what, n in already.items() if n) + ".")
    return "\n".join(lines)


async def shop(items):
    """Put free-text items on the shopping list, as the user wrote them. Returns the lines for the user."""
    items = [i.strip() for i in items if i.strip()]
    if not items:
        raise ToolError("Pass at least one item, as the user names it.")
    added = await cookidoo("add", order={"week": [], "recipes": [], "items": items})
    lines = [f"Na lista de compras: {', '.join(dict.fromkeys(items))}."]
    if already := len(set(items)) - added["items"]:
        lines.append(f"Já lá estavam: {already} artigo(s) na lista.")
    return "\n".join(lines)
