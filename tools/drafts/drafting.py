"""Making drafts: a recipe from a link or the user's words."""

import re
from urllib.parse import urlparse

from mcp.server.mcpserver.exceptions import ToolError
from cookbook import AISLE, CATEGORIES, aisle_names
from server import Refused
from drafts import config, cooklang, library, sources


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
