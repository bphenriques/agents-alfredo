"""What a plan or a shopping order changes, against what Cookidoo already holds."""


def restock(order, have):
    """What a send changes, given the list's free-text items `have`: (recipes to remove, items to remove, recipes to
    add, texts to add, ticked items to keep). Only what the earlier send added is replaced, and a ticked item stays."""
    old = order.get("sent") or {"recipes": [], "items": []}
    ticked = [i for i in old["items"] if i in have and have[i][1]]
    return (
        [r for r in old["recipes"] if r not in order["recipes"]],
        [i for i in old["items"] if i in have and not have[i][1]],
        [r for r in order["recipes"] if r not in old["recipes"]],
        [t for t in order["items"] if t not in {have[i][0] for i in ticked}],
        ticked,
    )


def held(pair, have):
    """Whether My week holds this [date, id] pair."""
    day, rid = pair
    return rid in {r["id"] for r in have.get(day, [])}
