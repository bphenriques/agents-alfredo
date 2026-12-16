"""The copy into the library: plain recipe data in, Cooklang files out."""

import html
import json
import re
import subprocess

from cookbook import PART, SYNC_TAG, UNITS, read, write
from cookidoo import config


# Each library folder (formatting.md), most specific first, with the Cookidoo categories whose new copies go to it.
FOLDERS = {
    "Sopas": {"Sopas"},
    "Bebidas": {"Bebidas"},
    "Sobremesas": {"Sobremesas", "Bolos e biscoitos", "Geleias, doces e compotas"},
    "Pratos": {
        "Pratos de carne",
        "Pratos de peixe e marisco",
        "Pratos vegetarianos",
        "Pratos de arroz e massa",
        "Outros pratos",
        "Menus e outros",
        "Entradas e saladas",
        "Salgados, tartes e pizas",
    },
    "Molhos": {"Molhos, temperos e patês"},
    "Acompanhamentos": {"Acompanhamentos"},
    "Bases": {"Básicos"},  # Cookidoo's mixed bag (doughs, prep, some sauces and sides): the user moves the odd one
    "Pequeno-almoço": {
        "Pequeno-almoço",
        "Breakfast",
        "Pães",
        "Breads and rolls",
        "Snacks e aperitivos",
        "Para os mais novos",
    },
}
DIFFICULTY = {
    "easy": "easy",
    "medium": "medium",
    "advanced": "hard",
}  # Cookidoo's difficulty, as formatting.md names it
MAX_SERVINGS = 100  # above it, Cookidoo's yield is a weight (750 g of sauce), not people
PROSE = str.maketrans({"@": "a", "#": "nº", "~": "-", "{": "(", "}": ")"})
# Thermomix symbols, private-use characters no font outside Cookidoo draws. Any other is a mode's icon after its name.
SYMBOLS = {"\ue003": "sentido inverso", "\ue002": "colher"}


def clean(text):
    """Cookidoo's marked-up text as one line of plain Cooklang prose: no markup, and nothing Cooklang would parse
    (an ingredient, cookware, timer or comment inside, a section or note at the start)."""
    text = re.sub(r"(?:Amassar\s*)?\ue001", "Amassar", html.unescape(re.sub(r"<[^>]+>", " ", text or "")))
    text = re.sub(r"[\ue000-\uf8ff]", lambda m: SYMBOLS.get(m.group(), ""), text)
    text = re.sub(r"\s+([.,;:!?)])", r"\1", " ".join(text.split()))  # tags leave a space before the punctuation
    text = text.translate(PROSE).replace("--", "-").replace("[-", "[").replace("-]", "]")
    return text.lstrip("=> ")


def parts(i):
    """An ingredient in the library's terms (formatting.md), as (name, quantity, unit, note): quantities such as 100 g,
    3 or "1.5 c. chá de" split into quantity and unit. Anything else (q.b., a range) stays as a note."""
    name, amount = clean(i["name"]).replace("%", ""), clean(i["amount"]).replace("%", "")
    name = name[:1].lower() + name[1:]
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)(?:\s*([^\W\d].*?))?(?:\s+de)?", amount)
    quantity, unit, note = (m.group(1).replace(",", "."), m.group(2) or "", "") if m else ("", "", amount)
    if part := PART.fullmatch(name):  # "dentes de alho" 2: alho, 2 dentes. By weight, just alho
        name, unit = part.group(2), unit or (part.group(1) if quantity else "")
    return name, quantity, UNITS.get(unit.lower(), unit), note


def ingredient(i):
    name, quantity, unit, note = parts(i)
    amount = f"{quantity}%{unit}" if unit else quantity
    remark = f"({note})" if note else ""
    return f"@{name}{{{amount}}}{remark}"


def folder_of(categories):
    """The folder for a new copy, or None when none of its Cookidoo categories is known."""
    return next((folder for folder, known in FOLDERS.items() if known & set(categories)), None)


def to_cook(r, tags):
    """A Cookidoo recipe as a Cooklang file in the library's layout (formatting.md): its photo is the .jpg beside it."""
    front = {
        "servings": r["servings"] if 0 < r["servings"] <= MAX_SERVINGS else None,
        "time": r["minutes"],
        "time.prep": r["active"] if 0 < r["active"] < r["minutes"] else None,
        "difficulty": DIFFICULTY.get(r["difficulty"], r["difficulty"]),
        "source": r["url"],
        "cookidoo": r["id"],
        "tags": tags,
    }
    lines = [
        "---",
        *(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in front.items() if v is not None),
        "---",
        "",
    ]
    lines += [", ".join(map(ingredient, r["ingredients"])) + ".", ""]
    for group in r["steps"]:
        if clean(group["title"]):
            lines += [f"= {clean(group['title'])} =", ""]
        lines += [p for text in group["texts"] for p in (clean(text), "")]
    lines += [f"> {clean(n)}" for n in r["notes"]]
    if r["utensils"]:
        lines.append(f"> Utensílios: {', '.join(map(clean, r['utensils']))}")
    return "\n".join(lines).rstrip() + "\n"


def write_if_changed(path, data):
    """Idempotent: an unchanged copy is not rewritten, so the site sees no change either."""
    if path.exists() and path.read_bytes() == data:
        return False
    write(path, data)
    return True


def synced_copies():
    """The library's Cookidoo copies by Cookidoo id, with the tags each has. A file cook cannot read is not one.
    Copies made before the `cookidoo:` field are still recognised by their tag and link, and get the field."""
    found = {}
    for f in sorted(config.LIBRARY.rglob("*.cook")):
        try:
            meta = read(f)["metadata"]["map"]
        except subprocess.CalledProcessError:
            continue
        tags = meta.get("tags") or []
        legacy = re.search(r"/recipes/recipe/[^/]+/(r\d+)", str(meta.get("source") or "")) if SYNC_TAG in tags else None
        if cid := meta.get("cookidoo") or (legacy and legacy.group(1)):
            found[cid] = (f, tags)
    return found


def apply(recipes, images):
    """Copy Cookidoo recipes into the library and report each one. A copy is found by its `cookidoo:` id wherever it
    is, keeps its folder and tags, and follows Cookidoo for everything else. A new one goes to its category's folder,
    and a recipe of the user's with the same name is never touched. Copies left out of the collection stay."""
    synced, report = synced_copies(), []
    names = {f.stem.casefold() for f in config.LIBRARY.rglob("*.cook")}  # the share ignores case
    copies = {path.stem.casefold() for path, _ in synced.values()}
    for r in recipes:
        unknown = ""
        if r["id"] in synced:
            path, tags = synced[r["id"]]
        else:
            name = clean(r["name"]).replace("/", "-")
            if name.casefold() in copies:  # two Cookidoo recipes share a name: the id tells them apart
                name = f"{name} ({r['id']})"
            elif name.casefold() in names:
                report.append(f"{name}: já existe uma receita tua com este nome, não foi tocada")
                continue
            if not (folder := folder_of(r["categories"])):
                folder, unknown = (
                    "Pratos",
                    f" (categoria {', '.join(r['categories']) or 'nenhuma'} sem pasta, ficou em Pratos)",
                )
            path = config.LIBRARY / folder / f"{name}.cook"
            path.parent.mkdir(exist_ok=True)
            names.add(name.casefold())
            copies.add(name.casefold())
            tags = [SYNC_TAG]
        label = path.relative_to(config.LIBRARY).with_suffix("").as_posix()
        existed = path.exists()
        image = path.with_name(f"{path.stem}.jpg")  # not with_suffix: a recipe name may contain a dot
        picture = images.get(r["id"]) if existed or not image.exists() else None  # a photo of yours is never replaced
        text = to_cook(r, tags)
        # cook accepts almost anything, so check the conversion kept exactly the recipe's ingredients and nothing else
        parsed = read(text=text)
        if (
            {i["name"] for i in parsed["ingredients"]} != {parts(i)[0] for i in r["ingredients"]}
            or parsed["cookware"]
            or parsed["timers"]
        ):
            report.append(f"{label}: a conversão não ficou certa, não foi escrita")
            continue
        changed = write_if_changed(path, text.encode())
        if picture is not None:
            changed = write_if_changed(image, picture) or changed
        if not changed:
            status = "sem alterações"
        else:
            status = "atualizada" if existed else "nova"
        report.append(f"{label}: {status}{unknown}")
    kept = {r["id"] for r in recipes}
    report += [
        f"{path.relative_to(config.LIBRARY).with_suffix('').as_posix()}: já não está na coleção, a cópia ficou"
        for cid, (path, _) in synced.items()
        if cid not in kept
    ]
    return report
