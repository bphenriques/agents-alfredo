"""Reading the recipe library: its dishes, their protein, finding them by words or by description, and rating them."""

import difflib
import json
import re
import subprocess
import sys
import urllib.request
from datetime import date, timedelta
from urllib.parse import quote

from mcp.server.mcpserver.exceptions import ToolError
from language import plain
from recipes import SYNC_TAG, aisle_names, read, read_aisle
from meals import config


RERANK_TIMEOUT = 60  # seconds: the server may be swapping its models, which takes up to 40
CLOSEST, CLOSE_ENOUGH = 8, 0.5  # how many recipes a description returns, and the least relevance each needs

# Whole words (plurals too) in ingredient names, Portuguese and English. Animals and processed meats only: cuts such
# as "lombo" name fish as often as meat. A recipe's `protein:` metadata wins over these.
MEAT = (
    "frango",
    "peru",
    "pato",
    "porco",
    "vaca",
    "novilho",
    "vitela",
    "borrego",
    "cabrito",
    "coelho",
    "entrecosto",
    "carne",
    "febra",
    "chouriço",
    "bacon",
    "presunto",
    "fiambre",
    "salsicha",
    "alheira",
    "chicken",
    "turkey",
    "duck",
    "pork",
    "beef",
    "veal",
    "lamb",
    "ham",
    "sausage",
    "chorizo",
    "mince",
)
FISH = (
    "bacalhau",
    "salmão",
    "atum",
    "peixe",
    "pescada",
    "dourada",
    "robalo",
    "sardinha",
    "cavala",
    "carapau",
    "truta",
    "camarão",
    "camarões",
    "gamba",
    "polvo",
    "lula",
    "marisco",
    "amêijoa",
    "mexilhão",
    "mexilhões",
    "fish",
    "salmon",
    "tuna",
    "cod",
    "hake",
    "prawn",
    "shrimp",
    "squid",
    "octopus",
    "sardine",
    "mackerel",
    "trout",
)
SECTIONS = {"talho": "meat", "peixaria": "fish"}  # aisle.conf sections whose foods count too, for those the words miss

# What the tools return is shown to the user as it is, so its labels are the household's language.
PROTEINS = {"meat": "carne", "fish": "peixe", "both": "carne e peixe", "vegetarian": "vegetariano", "unknown": "?"}
COURSES = {"Pratos": "main", "Sopas": "soup"}  # the library folders the planner plans from
RATINGS = {"liked": "favorita", "never": "nunca"}  # each rating's tag, which the Cookidoo sync keeps on its copies
AVOID_RECENT = timedelta(14)  # a new plan avoids the dishes committed this long before it
GATHERING = "grupos"  # a tag for dishes meant for guests, planned only when the user names one


def words(*terms):
    return re.compile(r"\b(?:" + "|".join(map(re.escape, terms)) + r")(?:s|es)?\b", re.IGNORECASE)


MEAT_RE, FISH_RE = words(*MEAT), words(*FISH)


def protein_of(ingredients, declared=None, sections=None):
    """A dish's protein: as declared, else from its ingredients' names and their aisle.conf sections."""
    if declared:
        return declared
    names, shelved = " | ".join(ingredients), {SECTIONS.get((sections or {}).get(plain(i))) for i in ingredients}
    meat, fish = bool(MEAT_RE.search(names)) or "meat" in shelved, bool(FISH_RE.search(names)) or "fish" in shelved
    if meat and fish:
        return "both"
    if meat or fish:
        return "meat" if meat else "fish"
    return "vegetarian"


def page(ident):
    """A library recipe's page on the site."""
    return f"{config.SITE}/recipe/{quote(ident)}.html"


def recipes_in(folder):
    """The recipes in a library folder, Cookidoo copies included, and the files cook could not read (one bad file
    never stops planning or a search)."""
    found, broken = [], []
    sections = {
        plain(n): plain(section or "")
        for section, lines in read_aisle(config.LIBRARY).items()
        for names in lines
        for n in names
    }
    for f in sorted((config.LIBRARY / folder).glob("*.cook")):
        ident = f"{folder}/{f.stem}"  # as plans link it: @./Pratos/Arroz de pato
        try:
            recipe = read(f)
        except subprocess.CalledProcessError:
            broken.append(ident)
            continue
        meta, ingredients = recipe["metadata"]["map"], [i["name"] for i in recipe["ingredients"]]
        tags = meta.get("tags") or []
        found.append(
            {
                "source": "cookidoo" if meta.get("cookidoo") else "library",
                "id": ident,
                "cookidoo_id": meta.get("cookidoo"),
                "name": f.stem,
                "url": page(ident),
                "protein": protein_of(ingredients, meta.get("protein"), sections),
                "minutes": meta.get("time"),
                "difficulty": meta.get("difficulty"),
                "servings": meta.get("servings"),
                "rating": next((r for r, t in RATINGS.items() if t in tags), None),
                "gathering": GATHERING in tags,
                "ingredients": ingredients,
                "tags": [t for t in tags if t != SYNC_TAG],
            }
        )
    return found, broken


def library():
    """The soups and mains to plan from, and the files cook could not read."""
    found = {"soup": [], "main": [], "broken": []}
    for folder, course in COURSES.items():
        here, broken = recipes_in(folder)
        found[course] += here
        found["broken"] += broken
    return found


def recent(start):
    """The dishes of the plans committed shortly before `start`, which a new plan avoids when it can."""
    found = set()
    for f in (config.LIBRARY / "plans").glob("*.menu"):
        try:
            begun = date.fromisoformat(f.stem)
        except ValueError:
            continue
        if start - AVOID_RECENT <= begun < start:
            found |= set(re.findall(r"@\./(.+?)\{", f.read_text()))
    return found


def dish(mains, name):
    """The main dish the user named."""
    try:
        return find(mains, name)
    except ToolError:
        if any(plain(name) in plain(f.stem) for f in config.LIBRARY.rglob("*.cook")):
            raise ToolError(
                f"{name!r} is in the library but not planned as a main dish: the user moves it into "
                "Pratos/, then ask again."
            ) from None
        raise


def find(dishes, name):
    """The one dish named `name`, or else the one whose name contains it."""
    matches = [r for r in dishes if plain(r["name"]) == plain(name)] or [
        r for r in dishes if plain(name) in plain(r["name"])
    ]
    if len(matches) != 1:
        raise ToolError(f"{len(matches)} dishes match {name!r}: {[r['name'] for r in matches[:6]]}")
    return matches[0]


def dictionary():
    """config/aisle.conf as {name: its line's first name}, accents and case aside: the library's one list of food names,
    plurals and English included, so salmon and salmões both mean salmão."""
    return {plain(n): plain(first) for n, first in aisle_names(config.LIBRARY).items()}


def holds(dish, query, aliases):
    """Whether a dish's name or ingredients name every word of `query`, as whole words (sal is not salmão), each also as
    the food the dictionary takes it for."""
    names = [dish["name"], *dish["ingredients"], *(aliases.get(plain(i), "") for i in dish["ingredients"])]
    for term in map(plain, query.split()):
        wanted = {
            term,
            aliases.get(term, term),
            aliases.get(re.sub(r"(o|a)es$", "ao", term), term),
            aliases.get(term.removesuffix("s"), term),
        }
        if not any(re.search(rf"\b{re.escape(w)}(s|es)?\b", plain(n)) for w in wanted for n in names if n):
            return False
    return True


def corrected(query, aliases, dishes):
    """`query` with each word that names nothing replaced by the closest word that does, or None when a word has none
    close (then it is a food the library lacks, not a typo)."""
    vocabulary = {w: w for name in aliases for w in name.split()}
    vocabulary |= {
        plain(w): w for d in dishes for n in [d["name"], *d["ingredients"]] for w in re.findall(r"\w[\w-]*", n)
    }
    fixed = []
    for term in query.split():
        t = plain(term)
        if {t, t.removesuffix("s"), re.sub(r"(o|a)es$", "ao", t)} & vocabulary.keys():
            fixed.append(term)
        elif close := difflib.get_close_matches(t, vocabulary, n=1, cutoff=0.8):
            fixed.append(vocabulary[close[0]])
        else:
            return None
    return " ".join(fixed) if fixed != query.split() else None


def card(dish):
    """A dish as the reranker reads it: what a description can ask of, without the steps (twice the time, no better)."""
    parts = [
        f"{dish['name']} ({dish['id'].split('/')[0]})",
        dish["minutes"] and f"{dish['minutes']} min",
        dish["difficulty"] and f"Dificuldade: {dish['difficulty']}",
        dish["tags"] and f"Etiquetas: {', '.join(dish['tags'])}",
        f"Ingredientes: {', '.join(dish['ingredients'])}",
    ]
    return ". ".join(p for p in parts if p) + "."


def closest(query, dishes):
    """The paths of the dishes the reranker finds most relevant to a description, or None when it cannot be reached."""
    if not dishes:
        return []
    body = {
        "model": config.RERANK_MODEL,
        "query": query,
        "documents": [card(d) for d in dishes],
        "top_n": CLOSEST,
        "instruction": "Dado um pedido de alguém sobre o que cozinhar, encontra as receitas que o satisfazem",
    }
    req = urllib.request.Request(
        f"{config.MODEL_URL}/rerank", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=RERANK_TIMEOUT) as r:
            results = json.loads(r.read())["results"]
    except (OSError, ValueError, KeyError) as e:
        print(f"rerank: {e}", file=sys.stderr)
        return None
    return [dishes[x["index"]]["id"] for x in results if x["relevance_score"] >= CLOSE_ENOUGH]


def retag(path, rating):
    """Set a recipe's rating tag (None clears it), checked through cook so a frontmatter it cannot rewrite is left as
    is."""
    tags = read(path)["metadata"]["map"].get("tags") or []
    want = [t for t in tags if t not in RATINGS.values()] + ([RATINGS[rating]] if rating else [])
    text = path.read_text()
    line = f"tags: {json.dumps(want, ensure_ascii=False)}"
    new, found = re.subn(r"(?m)^tags:.*$", lambda _: line, text, count=1)
    if not found:  # drafts write no tags, so the first rating adds the line
        if not want:
            return
        new = re.sub(r"(?s)\A(---\n.*?\n)(---\n)", lambda m: f"{m[1]}{line}\n{m[2]}", text, count=1)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(new)
    if read(tmp)["metadata"]["map"].get("tags") != want:
        tmp.unlink()
        raise ToolError(f"Could not set the tags of {path.stem}: the user edits its frontmatter by hand.")
    tmp.replace(path)
