"""What an order adds, against what Cookidoo already holds, so asking twice adds nothing twice."""


def missing(order, week, listed, items):
    """What of `order` Cookidoo lacks: (My week pairs, recipes for the shopping list, free-text items), given My week,
    the recipes on the list and its free-text items {id: (text, ticked)}. A ticked item was bought, so it is added
    again."""
    open_items = {text for text, ticked in items.values() if not ticked}
    return (
        [p for p in order["week"] if not held(p, week)],
        [r for r in dict.fromkeys(order["recipes"]) if r not in listed],
        [t for t in dict.fromkeys(order["items"]) if t not in open_items],
    )


def held(pair, have):
    """Whether My week holds this [date, id] pair."""
    day, rid = pair
    return rid in {r["id"] for r in have.get(day, [])}
