"""Reading the recipe library: its recipes, their protein, and finding them by words or by description."""

import difflib
import json
import re
import subprocess
import sys
import urllib.request
from urllib.parse import quote

from language import plain
from cookbook import LEVELS, SYNC_TAG, aisle_names, read, read_aisle
from recipes import config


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
DIFFICULTIES = {"easy": "fácil", "medium": "fácil ou média", "hard": "qualquer dificuldade"}  # the hardest allowed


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
    never stops a search)."""
    found, broken = [], []
    sections = {
        plain(n): plain(section or "")
        for section, lines in read_aisle(config.LIBRARY).items()
        for names in lines
        for n in names
    }
    for f in sorted((config.LIBRARY / folder).glob("*.cook")):
        ident = f"{folder}/{f.stem}"
        try:
            recipe = read(f)
        except subprocess.CalledProcessError:
            broken.append(ident)
            continue
        meta, ingredients = recipe["metadata"]["map"], [i["name"] for i in recipe["ingredients"]]
        tags = meta.get("tags") or []
        found.append(
            {
                "id": ident,
                "name": f.stem,
                "protein": protein_of(ingredients, meta.get("protein"), sections),
                "minutes": meta.get("time"),
                "difficulty": meta.get("difficulty"),
                "ingredients": ingredients,
                "tags": [t for t in tags if t != SYNC_TAG],
            }
        )
    return found, broken


def fits(r, max_minutes, difficulty, protein):
    """Whether a recipe meets every limit given. A field the recipe lacks never meets one."""
    if max_minutes and not (r["minutes"] and r["minutes"] <= max_minutes):
        return False
    if difficulty and not (r["difficulty"] in LEVELS and LEVELS.index(r["difficulty"]) <= LEVELS.index(difficulty)):
        return False
    return protein in (None, r["protein"])


def described(max_minutes, difficulty, protein):
    """The limits as the user reads them: até 20 min, vegetariano."""
    parts = [
        max_minutes and f"até {max_minutes} min",
        difficulty and DIFFICULTIES[difficulty],
        protein and PROTEINS[protein],
    ]
    return ", ".join(p for p in parts if p)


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
