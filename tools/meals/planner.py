"""Composing a plan from dishes and wishes under the household rules. Plain data in and out: no files, no clock."""

import random
import re
from datetime import date

from mcp.server.mcpserver.exceptions import ToolError
from language import DAY_NAMES, label, plain
from recipes import LEVELS
from meals import library


SOUP_DAYS = 3
MEAL_SERVINGS = 2  # one per adult, and a main lasts as many days as its servings cover
LEFTOVER_DAYS = 3  # days after cooking that leftovers are still eaten


def clash(a, b):
    """Two neighbouring mains that break a rule: the same protein, or both hard."""
    if a is None or b is None:
        return False
    meat = a["protein"] in ("meat", "both") and b["protein"] in ("meat", "both")
    fish = a["protein"] in ("fish", "both") and b["protein"] in ("fish", "both")
    hard = a["difficulty"] == "hard" and b["difficulty"] == "hard"
    return meat or fish or hard


def within(r, limit):
    """Whether a main fits a limit {"max_minutes": n, "difficulty": the hardest allowed}. A missing field never fits."""
    limit = limit or {}
    if limit.get("max_minutes") and not (r["minutes"] and r["minutes"] <= limit["max_minutes"]):
        return False
    return not limit.get("difficulty") or (
        r["difficulty"] in LEVELS and LEVELS.index(r["difficulty"]) <= LEVELS.index(limit["difficulty"])
    )


def described(limit):
    parts = ([f"até {limit['max_minutes']} min"] if limit.get("max_minutes") else []) + (
        [{"easy": "fácil", "medium": "fácil ou média", "hard": "qualquer dificuldade"}[limit["difficulty"]]]
        if limit.get("difficulty")
        else []
    )
    return ", ".join(parts)


def check(max_minutes, difficulty):
    """The limit a tool was asked for, or None."""
    if difficulty not in (None, *LEVELS):
        raise ToolError(f"difficulty must be easy, medium or hard, not {difficulty!r}.")
    if max_minutes is not None and max_minutes <= 0:
        raise ToolError("max_minutes must be a positive number of minutes.")
    return {k: v for k, v in {"max_minutes": max_minutes, "difficulty": difficulty}.items() if v} or None


def suits(r, wish):
    """Whether a main fits what a day's wish asks of it: a protein, a time limit, one of the dishes it allows."""
    return (
        r["protein"] == wish.get("protein", r["protein"])
        and within(r, wish.get("limit"))
        and r["id"] in wish.get("only", [r["id"]])
    )


def compose(span, soups, mains, planned, keep_mains, keep_soups, exclude, recent=frozenset(), wishes=None):
    """A plan that keeps the fixed days and fills the rest by the household rules, each main followed by its leftovers
    while its portions last. Seeded by the start day, so the same inputs give the same plan and a change touches only
    what it names. `wishes` is {date: wish} (see wish_of): who eats that day, or a note that it needs no dinner, and
    what its main must be, which wins over the rules. Dishes in `recent` (the last two weeks) come last among those
    that fit."""
    wishes = wishes or {}
    people = [wishes.get(d.isoformat(), {}).get("people", MEAL_SERVINGS) for d in span]
    skip = [wishes.get(d.isoformat(), {}).get("skip") for d in span]
    rng = random.Random(span[0].isoformat())
    by_id = {r["id"]: r for r in soups + mains}
    pool = [r for r in mains if r["id"] not in exclude and r.get("rating") != "never" and not r.get("gathering")]
    soup_pool = [r for r in soups if r["id"] not in exclude and r.get("rating") != "never" and not r.get("gathering")]

    def rank(r):
        return r["id"] in recent, r.get("rating") != "liked"

    rng.shuffle(pool)
    rng.shuffle(soup_pool)
    notes = []

    chosen, fixed, leftover = [None] * len(span), [None] * len(span), [False] * len(span)
    for i, d in enumerate(span):
        if d.isoformat() in planned:
            chosen[i], fixed[i] = planned[d.isoformat()], "cookidoo"
        elif keep_mains.get(d.isoformat()) in by_id:
            chosen[i], fixed[i] = by_id[keep_mains[d.isoformat()]], "kept"
    used = {r["id"] for r in chosen if r} | {s for s in keep_soups.values() if s in by_id}

    def cover(i, r):
        """The days dish r feeds if cooked on day i: that day, then, while its portions last, the next free days eaten
        at home (a day out keeps them for the one after), for at most LEFTOVER_DAYS."""
        days, left, j = [i], (r["servings"] or people[i]) - people[i], i + 1
        while j < len(span) and j - i <= LEFTOVER_DAYS and (skip[j] or chosen[j] is None and left >= people[j]):
            if not skip[j]:
                days.append(j)
                left -= people[j]
            j += 1
        return days

    def place(i, r):
        days = cover(i, r)
        for j in days:
            chosen[j], leftover[j] = r, j > i
        used.add(r["id"])
        return days

    def unplace(days):
        used.discard(chosen[days[0]]["id"])
        for j in days:
            chosen[j], leftover[j] = None, False

    def eaten(start, step):
        """The dish of the nearest day with dinner from `start`, going by `step`."""
        j = start
        while 0 <= j < len(span) and skip[j]:
            j += step
        return chosen[j] if 0 <= j < len(span) else None

    def options(i):
        """Unused dishes for day i that fit its wish, and those of them that follow the rules, the wanted protein
        first."""
        wish = wishes.get(span[i].isoformat(), {})
        free = [r for r in pool if r["id"] not in used and suits(r, wish)]
        last = next((c["protein"] for c in reversed(chosen[:i]) if c and c["protein"] in ("meat", "fish")), "fish")
        want = wish.get("protein") or ("fish" if last == "meat" else "meat")
        fits = [r for r in free if (r["servings"] or MEAL_SERVINGS) >= people[i]]
        fits = [r for r in fits if not clash(r, eaten(i - 1, -1)) and not clash(r, eaten(cover(i, r)[-1] + 1, 1))]
        return sorted(fits, key=lambda r: (r["protein"] != want, *rank(r))), free, want

    def fill(i):
        """Backtracking: a greedy pass can corner itself (hard, then hard or same protein) when a valid plan exists."""
        if i == len(span):
            return True
        if chosen[i] or skip[i]:
            return fill(i + 1)
        for r in options(i)[0][:6]:
            days = place(i, r)
            if fill(days[-1] + 1):
                return True
            unplace(days)
        return False

    for i in range(len(span)):  # a fixed day's leftovers come first, so the dishes around them are chosen to fit
        if fixed[i]:
            place(i, chosen[i])

    if not fill(0):  # no plan follows every rule: fill in order and say where it breaks
        for i, d in enumerate(span):
            if chosen[i] or skip[i]:
                continue
            fits, free, want = options(i)
            pick = next(iter(fits), None) or next(iter(free), None)
            if pick is None:
                limit = described(wishes.get(d.isoformat(), {}).get("limit") or {})
                notes.append(
                    f"{label(d)}: não há mais pratos "
                    + (f"({limit}) por usar." if limit else f"de {library.PROTEINS.get(want, want)} por usar.")
                )
                continue
            serves = pick["servings"] or MEAL_SERVINGS
            if serves < people[i]:
                notes.append(f"{label(d)}: nenhum prato serve {people[i]}, e {pick['name']} serve {serves}.")
            elif not fits:
                protein = library.PROTEINS[pick["protein"]]
                notes.append(f"{label(d)}: {pick['name']} fica junto de outro prato de {protein} ou difícil.")
            place(i, pick)

    blocks = []
    for b in range(0, len(span), SOUP_DAYS):
        start, end = span[b], span[min(b + SOUP_DAYS, len(span)) - 1]
        fresh = sorted((r for r in soup_pool if r["id"] not in used), key=rank)
        soup = by_id.get(keep_soups.get(start.isoformat())) or next(iter(fresh), None)
        if soup:
            used.add(soup["id"])
        blocks.append({"start": start.isoformat(), "end": end.isoformat(), "soup": soup})

    alternatives = {
        p: sorted((r for r in pool if r["id"] not in used and r["protein"] == p), key=rank)[:3]
        for p in ("meat", "fish", "vegetarian")
    }
    days = [
        {
            "date": d.isoformat(),
            "main": chosen[i],
            "fixed": fixed[i],
            "leftover": leftover[i],
            "people": people[i],
            "note": skip[i],
        }
        for i, d in enumerate(span)
    ]
    return {"days": days, "soups": blocks, "alternatives": alternatives, "notes": notes}


def resolve(state, day):
    """A day of the current plan from what the user or the table says: 2026-10-28, 28/10, qua, quarta, 4f (4ª feira)
    or a dish on it."""
    dates = [d["date"] for d in state["plan"]["days"]]
    text = plain(day)
    weekday = DAY_NAMES.get(re.sub(r"[ -]feira$", "", text))  # whole words: a dish such as quiche is no day
    for iso in dates:
        d = date.fromisoformat(iso)
        if text in (iso, f"{d:%d/%m}", f"{d.day}/{d.month}") or weekday == d.weekday():
            return iso
    for d in state["plan"]["days"]:
        if d["main"] and text in plain(d["main"]["name"]):
            return d["date"]
    raise ToolError(f"{day!r} is neither a day nor a dish of the current plan ({', '.join(map(label, dates))}).")


DISH = ("recipe", "ingredient", "protein", "max_minutes", "difficulty")  # what a wish asks of a day's main


def merged(old, change):
    """A day's wish after a change: eating out or a note replaces what was asked of its dinner, and the reverse."""
    new = old | {k: v for k, v in change.items() if k not in ("day", "swap")}
    if change.get("away") or change.get("note"):
        new = {k: v for k, v in new.items() if k not in DISH}
    elif any(k in change for k in DISH) or change.get("away") is False:
        new = {k: v for k, v in new.items() if k not in ("away", "note")}
    return new


def wish_of(stored, mains, aliases, limit=None):
    """A day's stored wish as compose takes it: who eats, whether it needs no dinner, and what its main must be."""
    wish = {"people": stored.get("people", MEAL_SERVINGS), "skip": "fora" if stored.get("away") else stored.get("note")}
    if stored.get("protein"):
        wish["protein"] = stored["protein"]
    own = check(stored.get("max_minutes"), stored.get("difficulty"))
    day_limit = {**(limit or {}), **(own or {})}
    if day_limit:
        wish["limit"] = day_limit
    if food := stored.get("ingredient"):
        only = [r["id"] for r in mains if library.holds(r, food, aliases)]
        if not only and (fixed := library.corrected(food, aliases, mains)):
            only = [r["id"] for r in mains if library.holds(r, fixed, aliases)]
        if not only:
            raise ToolError(f"No main dish with {food!r} in the library.")
        wish["only"] = only
    return wish


def place(wishes, span, fixed, stored, limit, today):
    """The wishes by day, merged into `stored`, and the week's limit. A dish wished without a day goes on the first
    free day from `today` on: neither `fixed` by My week nor wished already."""
    stored = dict(stored)
    frame = {"plan": {"days": [{"date": d.isoformat(), "main": None} for d in span]}}
    for wish in wishes:
        if wish.get("day"):
            iso = resolve(frame, wish["day"])
        elif any(k in wish for k in ("recipe", "ingredient", "protein")):
            iso = next((d.isoformat() for d in span if d >= today and d.isoformat() not in fixed | stored.keys()), None)
            if iso is None:
                raise ToolError("No free day left this week for that wish: give it a day.")
        elif any(k in wish for k in ("people", "away", "note", "swap")):
            raise ToolError("Who eats, a dinner out or a note is about one day: give it a day.")
        else:
            limit = check(wish.get("max_minutes"), wish.get("difficulty")) or limit
            continue
        stored[iso] = merged(stored.get(iso, {}), wish)
    return stored, limit


def kept(state, skip_soup=None):
    """The current plan's cooked mains and its soups, by date: what a change keeps unless it frees their day."""
    plan = state["plan"]
    mains = {d["date"]: d["main"]["id"] for d in plan["days"] if d["main"] and not d.get("leftover")}
    soups = {b["start"]: b["soup"]["id"] for b in plan["soups"] if b["soup"] and b["start"] != skip_soup}
    return mains, soups
