"""A recipe as a Cooklang draft: its numbers checked against the source, translated, written and linted."""

import json
import re
from fractions import Fraction

from cookbook import PART, UNITS, read
from drafts import model


REQUIRED = ("servings", "time", "difficulty")  # formatting.md's
FIELDS = (*REQUIRED, "time.prep", "time.cook", "description", "source", "author", "tags", "cookidoo")
CHECK = "> Check:"  # a doubt in the draft, which the user deletes once resolved
# Brazilian words the model slips into European Portuguese, with the Portuguese for each.
BRAZILIAN = {
    "assadeira": "tabuleiro",
    "barbante": "cordel",
    "gergelim": "sésamo",
    "saquê": "saqué",
    "talharim": "massa",
    "talharins": "massa",
    "café da manhã": "pequeno-almoço",
    "creme de leite": "natas",
    "geladeira": "frigorífico",
    "xícara": "chávena",
    "suco": "sumo",
    "abacaxi": "ananás",
    "enquanto isso": "entretanto",
    "liquidificador": "liquidificadora",
    "cebolinha": "cebolinho",
    "pimentão": "pimento",
    "abobrinha": "curgete",
    "carne moída": "carne picada",
    "farinha de rosca": "pão ralado",
    "fubá": "farinha de milho",
    "sorvete": "gelado",
}

# Spoken and written numbers a quantity may come from, Portuguese and English.
NUMBER_WORDS = {
    "um": 1,
    "uma": 1,
    "dois": 2,
    "duas": 2,
    "três": 3,
    "quatro": 4,
    "cinco": 5,
    "seis": 6,
    "sete": 7,
    "oito": 8,
    "nove": 9,
    "dez": 10,
    "meio": 0.5,
    "meia": 0.5,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "half": 0.5,
}
VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8"}


def numbers(text, words=True):
    """Every number written in `text`, as digits, fractions or (with `words`) words."""
    for k, v in VULGAR.items():
        text = text.replace(k, f" {v}")
    found = {float(Fraction(m.replace(",", "."))) for m in re.findall(r"\d+/\d+|\d+(?:[.,]\d+)?", text)}
    found |= {float(v) for w, v in NUMBER_WORDS.items() if words and re.search(rf"\b{w}\b", text, re.IGNORECASE)}
    return found


def number(quantity):
    try:
        return float(Fraction(VULGAR.get(quantity, quantity).replace(",", ".")))
    except (ValueError, ZeroDivisionError):
        return None


def check(recipe, names):
    """Empties quantities the source does not state, names ingredients and units in Portuguese, and returns the
    doubts."""
    doubts = []
    for x in recipe["ingredients"]:
        source, issues = x["line"] or recipe["evidence"], []
        if x["quantity"] and number(x["quantity"]) not in numbers(source):
            issues.append(f"the source does not say {x['quantity']} {x['unit']}".rstrip() + ", left empty")
            x["quantity"] = x["unit"] = ""
        elif not x["quantity"] and numbers(source):
            issues.append("no quantity")
        if x["name"].lower() not in source.lower():
            issues.append("not in the source as such" + (f" ({x['line']!r})" if x["line"] else ""))
        x["name"] = names.get(x["name"].lower(), x["name"].lower())
        x["unit"] = UNITS.get(x["unit"].lower(), x["unit"])
        if issues:
            doubts.append(f"{x['name']}: " + "; ".join(issues))
    for field, label in (("servings", "servings"), ("time", "total time"), ("steps", "steps"), ("image", "photo")):
        if not recipe[field]:
            doubts.append(f"no {label} in the source")
    return doubts


def translate(recipe, keep_name=False):
    """Puts the name, steps and ingredient notes in European Portuguese, by the model, and says whether that changed
    them."""
    before = {"name": recipe["name"], "steps": recipe["steps"], "notes": [x["note"] for x in recipe["ingredients"]]}
    reply = model.ask_model(
        f"{json.dumps(before, ensure_ascii=False)}\n\n"
        "Give this recipe's name, steps and ingredient notes, in order, in European Portuguese (Portugal, not Brazil), "
        "keeping every number and the meaning. Any already in Portuguese stays unchanged.",
        {
            "type": "object",
            "required": ["name", "steps", "notes"],
            "properties": {
                "name": {"type": "string"},
                "steps": {"type": "array", "items": {"type": "string"}},
                "notes": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
    reply["steps"] = [re.sub(r"^\d+[.)]\s*", "", s) for s in reply["steps"]]  # the model numbers them at times
    if keep_name:
        reply["name"] = before["name"]
    if reply == before:
        return False
    for field in ("steps", "notes"):
        if len(reply[field]) != len(before[field]):
            recipe["notes"].append(f"the translation changed the number of {field}, so they stay as in the source")
            reply[field] = before[field]
    recipe["notes"].append("the name, steps and notes were translated by the model")
    recipe["notes"] += [
        f"step {i}: the translation changed its numbers"
        for i, (a, b) in enumerate(zip(before["steps"], reply["steps"]), 1)
        if numbers(a, words=False) != numbers(b, words=False)
    ]  # "um" and "uma" are articles too
    for x, note in zip(recipe["ingredients"], reply.pop("notes")):
        x["note"] = note
    recipe |= reply
    return True


def ingredients(recipe):
    """The recipe's one ingredient paragraph."""

    def one(x):
        amount = f"{x['quantity']}%{x['unit']}" if x["quantity"] and x["unit"] else x["quantity"]
        note = re.sub(r"[()]", "", x["note"]).strip()
        return f"@{x['name']}{{{amount}}}" + (f"({note})" if note else "")

    return ", ".join(map(one, recipe["ingredients"])) + "."


def cooklang(recipe, doubts=()):
    """The draft's text. Its photo is the .jpg beside it, which cook finds by name (an `image:` field breaks it in a
    folder)."""
    meta = {
        "servings": recipe["servings"],
        "time": recipe["time"],
        "time.prep": recipe["prep"],
        "time.cook": recipe["cook"],
        "difficulty": recipe["difficulty"],
        "source": recipe["url"],
        "author": recipe["author"],
    }
    front = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in meta.items() if v)
    checks = "".join(f"{CHECK} {d}\n" for d in doubts) + ("\n" if doubts else "")
    return f"---\n{front}\n---\n\n{checks}{ingredients(recipe)}\n\n" + "\n\n".join(recipe["steps"]) + "\n"


def lint(path):
    """What formatting.md asks of a recipe that code can check, as doubts: the user fixes each, so none can loop."""
    recipe = read(path)
    names, twice = [x["name"] for x in recipe["ingredients"]], set()
    for section in recipe["sections"]:  # each `= Component =` may list its own ingredients
        used = [
            names[i["index"]]
            for c in section["content"]
            if c["type"] == "step"
            for i in c["value"]["items"]
            if i["type"] == "ingredient"
        ]
        twice |= {n for n in used if used.count(n) > 1}
    meta = recipe["metadata"]["map"]
    found = [f"no {field}" for field in REQUIRED if field not in meta]
    found += [f"{field}: not a field formatting.md knows" for field in meta if field not in FIELDS]
    steps = [c["value"]["items"] for s in recipe["sections"] for c in s["content"] if c["type"] == "step"]
    if steps and not any(i["type"] == "ingredient" for i in steps[0]):
        found.append("the first paragraph is not the ingredient list: a description goes in the `description:` field")
    found += [f"{n}: listed twice, give one total" for n in sorted(twice)]
    for x in recipe["ingredients"]:
        quantity = (x["quantity"] or {}).get("value") or {}
        if quantity.get("type") == "text" and re.match(r"\d", quantity["value"]):
            found.append(
                f"{x['name']}: {{{quantity['value']}}} is text to cook and does not scale: "
                "one number, then % and the unit"
            )
        if x["name"][:1].isupper():
            found.append(f"{x['name']}: lowercase, as the shop sells it")
        if part := PART.fullmatch(x["name"]):
            found.append(f"{x['name']}: name the product, {part.group(2)!r}, and put {part.group(1)!r} in the unit")
        unit = (x["quantity"] or {}).get("unit") or ""
        if unit.lower() in UNITS:
            found.append(
                f"{x['name']}: "
                + (
                    f"write {unit!r} as {UNITS[unit.lower()]!r}"
                    if UNITS[unit.lower()]
                    else f"a plain count has no unit, not {unit!r}"
                )
            )
    text = path.read_text()
    found += [
        f"{w!r} is Brazilian: write {pt!r}"
        for w, pt in BRAZILIAN.items()
        if re.search(rf"\b{w}s?\b", text, re.IGNORECASE)
    ]
    return found


def add_checks(path, doubts):
    text = path.read_text()
    end = text.find("\n---\n", 3) + 5 if text.startswith("---\n") else 0
    path.write_text(text[:end] + "\n" + "".join(f"{CHECK} {d}\n" for d in doubts) + text[end:])
