"""Making drafts: a recipe from a link or the user's words, and aisle.conf with what it lacks."""

import re
from urllib.parse import urlparse

from mcp.server.mcpserver.exceptions import ToolError
from cookbook import AISLE, CATEGORIES, aisle_names, read_aisle
from server import Refused
from drafts import config, cooklang, deadline, library, model, sources


def new(url, text, name=None, category=None):
    if url and urlparse(url).scheme not in ("http", "https"):  # urllib would read a file:// one
        raise Refused(f"{url} is not a web address.")
    host = urlparse(url or "").hostname or ""
    if text:
        recipe = sources.from_text(text)
    elif any(host == h or host.endswith(f".{h}") for h in sources.VIDEO_HOSTS):
        recipe = sources.from_video(url)
    else:
        recipe = sources.from_page(url)
    recipe |= {"url": url} | {k: v for k, v in (("name", name), ("category", category)) if v}
    if recipe["category"] not in CATEGORIES:
        raise ToolError(f"The model gave the category {recipe['category']!r}, not one of the library's: try again.")
    translated = cooklang.translate(recipe, keep_name=bool(name))
    name = re.sub(r'[/\\:*?"<>|]', "", recipe["name"]).strip() or "Receita"
    name = name[0].upper() + name[1:]
    draft = config.DRAFTS / recipe["category"] / f"{name}.cook"
    if found := library.named(config.DRAFTS, name):
        raise Refused(f"A draft {found[0]} exists already: review it, or delete it to start over.")
    draft.parent.mkdir(parents=True, exist_ok=True)
    if recipe["image"] and not sources.save_photo(recipe["image"], draft.with_suffix(".jpg")):
        recipe["notes"].append(f"the photo could not be saved: {recipe['image']}")
        recipe["image"] = None
    names = {n.lower(): first for n, first in aisle_names(config.LIBRARY).items()}
    doubts = recipe["notes"] + cooklang.check(recipe, names)
    if translated:
        doubts += [
            f"{x['name']}: no Portuguese name in config/{AISLE}"
            for x in recipe["ingredients"]
            if x["name"].lower() not in names
        ]
    draft.write_text(cooklang.cooklang(recipe, doubts))
    facts = [
        recipe["servings"] and f"{recipe['servings']} servings",
        recipe["time"] and f"{recipe['time']} min",
        recipe["difficulty"],
        f"photo: {recipe['image'] or 'none'}",
    ]
    taken = " A recipe of that name is in the library already." if library.named(config.LIBRARY, name) else ""
    lines = [
        f"{name}: drafted in drafts/{recipe['category']}/, its folder in the library (move it to change it).{taken}",
        " · ".join(filter(None, facts)),
        "",
        f"```\n{cooklang.ingredients(recipe)}\n```",
        "",
    ]
    if doubts:
        lines += [
            f"{len(doubts)} to check, each a `{cooklang.CHECK}` line in the draft: fix it there, then delete the line."
        ]
        lines += [f"- {d}" for d in doubts]
    else:
        lines.append("Nothing to check.")
    return "\n".join(lines + ["", "Approve it to move it into the library."])


def aisle():
    """Draft config/aisle.conf with every ingredient it lacks, each in a section with its other names."""
    sections = read_aisle(config.LIBRARY)
    groups = [g for gs in sections.values() for g in gs]
    known, firsts = {n.lower() for g in groups for n in g}, {g[0]: g for g in groups}
    lacking, joined, added = sorted(library.missing(config.LIBRARY)), [], 0
    for i in range(0, len(lacking), 20):
        if deadline.left() < 120:  # a batch takes up to a minute: what is left stays unplaced, for the next run
            break
        batch = [n for n in lacking[i : i + 20] if n.lower() not in known]
        listing = "\n".join(f"[{s}] " + "; ".join("|".join(g) for g in gs) for s, gs in sections.items() if s)
        reply = model.ask_model(
            f"A shopping list's sections, each with its products (a product's names joined by |):\n{listing}\n\n"
            "For each ingredient below give its section; `names`, every name a shop sells it under: singular and "
            "plural, in Portuguese and in English; and `joins`, the first name of a product above only when it is the "
            'very same item under another name, else "". A kind, a form or a dish is another product: sal marinho '
            "is not sal, cayenne pepper is not pimenta, cooking oil is not azeite, pickled onions are not cebola, "
            "mashed potato is not batata.\nIngredients:\n" + "\n".join(f"- {n}" for n in batch),
            {
                "type": "object",
                "required": ["items"],
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["name", "section", "joins", "names"],
                            "properties": {
                                "name": {"type": "string"},
                                "section": {"enum": [s for s in sections if s]},
                                "joins": {"type": "string"},
                                "names": {"type": "array", "minItems": 2, "items": {"type": "string"}},
                            },
                        },
                    }
                },
            },
        )
        for x in reply["items"]:
            if x["name"] not in batch:
                continue
            names = []
            for n in (n.strip() for n in [x["name"], *x["names"]]):
                if n and n.lower() not in known:
                    names.append(n)
                    known.add(n.lower())
            if not names:
                continue
            if group := firsts.get(x["joins"]):
                group += names
                joined.append(f"{group[0]}: + {', '.join(names)}")
            else:
                sections[x["section"]].append(names)
                added += 1
    unplaced = [n for n in lacking if n.lower() not in known]
    config.DRAFTS.mkdir(exist_ok=True)
    blocks = [
        ("" if s is None else f"[{s}]\n") + "\n".join("|".join(g) for g in gs) for s, gs in sections.items() if s or gs
    ]
    (config.DRAFTS / AISLE).write_text("\n\n".join(blocks) + "\n")
    lines = [f"Drafted drafts/{AISLE}: {added} new products, {len(joined)} joined to existing ones."]
    if joined:
        lines += ["Joined, so check these: a wrong join merges two products in the shopping list."]
        lines += [f"- {j}" for j in joined]
    if unplaced:
        lines.append(
            f"Not placed: {', '.join(unplaced)}. After this draft is promoted, `draft_aisle` tries them again."
        )
    return "\n".join(lines + ["", f"Review the file, then approve it to replace config/{AISLE}."])
