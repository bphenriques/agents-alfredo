"""The current plan: its file and lock, its menu in the library, and how it reads to the user."""

import asyncio
import contextlib
import fcntl
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote

from mcp.server.mcpserver.exceptions import ToolError
from language import label
from recipes import write
from meals import config, library, planner


plan_lock = asyncio.Lock()  # one change to the current plan at a time, in this server


def today():
    """The day plans are read against: the one clock tests fix."""
    return date.today()


SHOWN_FOR = timedelta(hours=1)  # a "sim" in a later chat must not save a plan the user no longer has in front of them


def link(r):
    return f"[{r['name']}]({r['url']})" + (" (Cookidoo)" if r["source"] == "cookidoo" else "")


def soup_starts(plan):
    """{date: soup} for the day each soup batch is made."""
    return {b["start"]: b["soup"] for b in plan["soups"] if b["soup"]}


def menu(plan):
    """The plan as a Cooklang .menu file: library dishes as references the site links and cook can shop from,
    anything else (a My week dish not in the library) as plain text."""
    days, soups = plan["days"], soup_starts(plan)
    lines = ["---", f'description: "Plano de refeições {label(days[0]["date"])} a {label(days[-1]["date"])}"', "---"]
    for d in days:
        dishes = [r for r in (d["main"], soups.get(d["date"])) if r]
        items = [
            f"- sobras: {r['name']}"
            if r is d["main"] and d.get("leftover")  # text, so the dish is shopped for once
            else f"- @./{r['id']}{{}}"
            if r["id"] != r["cookidoo_id"]
            else f"- {r['name']} (Cookidoo)"  # a My week dish not in the library
            for r in dishes
        ]
        items = ([f"- {d['note']}"] if d.get("note") else []) + items or ["- por decidir"]
        lines += [
            "",
            f"== {label(d['date'])} ({d['date']}) ==",
            "",
            "Jantar: \\",
            *[f"{i} \\" for i in items[:-1]],
            items[-1],
        ]
    return "\n".join(lines) + "\n"


def menu_path(state):
    return config.LIBRARY / "plans" / f"{state['start']}.menu"


def write_menu(state):
    """Write the plan's .menu, only when it changed, so the site rebuilds only on a real change."""
    path, text = menu_path(state), menu(state["plan"])
    if not path.exists() or path.read_text() != text:
        path.parent.mkdir(exist_ok=True)
        write(path, text)


def summary(state):
    """What Alfredo says: a table of the dish names per day, then the plan's page once it is committed (the links
    live there), or the question whether to commit it. A table, because the model redraws plain lines as one and
    fills its cells by guessing."""
    plan, lines = state["plan"], ["| Dia | Jantar | Sopa |", "|---|---|---|"]
    for d in plan["days"]:
        main = d["main"]
        block = next(b for b in plan["soups"] if b["start"] <= d["date"] <= b["end"])
        if d.get("note"):
            dish = d["note"]
        elif not main:
            dish = "por decidir"
        elif d.get("leftover"):
            dish = f"sobras de {main['name']}"
        else:
            dish = main["name"]
        if main and not d.get("leftover") and d.get("people", planner.MEAL_SERVINGS) != planner.MEAL_SERVINGS:
            dish += f" ({d['people']} pessoas)"
        if not block["soup"]:
            soup = "por decidir"
        elif block["start"] == d["date"]:
            soup = block["soup"]["name"]
        else:
            soup = "sobras"
        lines.append(f"| {label(d['date'])} | {dish} | {soup} |")
    lines.append("")
    if state.get("limit"):
        lines.append(f"Pratos: {planner.described(state['limit'])}.")
    lines += [f"Nota: {n}" for n in plan["notes"]]
    if state.get("committed"):
        lines += ["", f"Plano guardado: {config.SITE}/menu/plans/{quote(state['start'])}.html"]
    else:
        lines += ["", "Rascunho, ainda não guardado. Guardo este plano?"]
    return "\n".join(lines)


@contextlib.asynccontextmanager
async def changing_plan():
    """One change to the plan at a time, in this server and across `meals relink`, which drafts runs."""
    async with plan_lock:
        with open(lock_file(), "w") as lock:
            await asyncio.to_thread(fcntl.flock, lock, fcntl.LOCK_EX)
            yield


def lock_file():
    return config.PLAN.with_name(f".{config.PLAN.name}.lock")


def load():
    if not config.PLAN.exists():
        raise ToolError("There is no plan yet: call plan_week first.")
    return json.loads(config.PLAN.read_text())


def shown_lately(state):
    return datetime.now() - datetime.fromisoformat(state.get("shown", "2000-01-01")) <= SHOWN_FOR


def save(state):
    """Every save is followed by showing the plan, so it also records when it was last shown."""
    state["shown"] = datetime.now().isoformat(timespec="seconds")
    write(config.PLAN, json.dumps(state, ensure_ascii=False))


def placed():
    """The [date, Cookidoo id] pairs commits put in My week."""
    return load().get("in_week", []) if config.PLAN.exists() else []


def plan_span(state):
    return [date.fromisoformat(state["start"]) + timedelta(n) for n in range(state["days"])]


def cooked_on(state, iso):
    """The day the dish eaten on `iso` is cooked: that day, or the one whose leftovers it has."""
    days = state["plan"]["days"]
    i = next(n for n, d in enumerate(days) if d["date"] == iso)
    while i and days[i].get("leftover"):
        i -= 1
    return days[i]["date"]


def relink(old, new):
    """Point the saved plans and the current one at a recipe that moved or was renamed (Pratos/Arroz de pato), and
    return how many saved plans changed."""
    leftovers = re.compile(
        rf"(?m)^(- sobras: ){re.escape(old.split('/')[-1])}( \\)?$"
    )  # the whole name: Frango is not Frango assado
    changed = 0
    with open(lock_file(), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for menu in (config.LIBRARY / "plans").glob("*.menu"):
            text = menu.read_text()
            relinked = leftovers.sub(
                lambda m: f"{m[1]}{new.split('/')[-1]}{m[2] or ''}", text.replace(f"@./{old}{{", f"@./{new}{{")
            )
            if relinked != text:
                write(menu, relinked)
                changed += 1
        if config.PLAN.exists():
            write(config.PLAN, json.dumps(renamed(json.loads(config.PLAN.read_text()), old, new), ensure_ascii=False))
    return changed


def renamed(state, old, new):
    """The current plan pointing at `new` wherever it pointed at `old`, or its next save writes the old one back."""

    def walk(node):
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        node = {k: walk(v) for k, v in node.items()}
        if node.get("id") == old:  # only library ids look like Folder/Name
            node |= {"id": new, "name": new.split("/")[-1], "url": library.page(new)}
        return node

    state = walk(state)
    state["exclude"] = [new if x == old else x for x in state.get("exclude", [])]
    return state
