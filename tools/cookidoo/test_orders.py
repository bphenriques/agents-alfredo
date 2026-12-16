from cookidoo import orders


def test_an_order_adds_only_what_cookidoo_lacks():
    week = {"2026-10-26": [{"id": "r1", "name": "Lasanha de atum", "url": "u"}]}
    items = {"i1": ("cebola 3", False), "i2": ("alho 4 dentes", True)}
    order = {
        "week": [["2026-10-26", "r1"], ["2026-10-27", "r2"]],
        "recipes": ["r1", "r2", "r2"],
        "items": ["cebola 3", "alho 4 dentes", "sal"],
    }
    assert orders.missing(order, week, {"r1"}, items) == (
        [["2026-10-27", "r2"]],
        ["r2"],
        ["alho 4 dentes", "sal"],  # a ticked item was bought, so it goes on again
    )


def test_my_week_is_matched_by_day_and_id():
    have = {"2026-10-26": [{"id": "r20307", "name": "Lasanha de atum", "url": "u"}]}
    assert orders.held(["2026-10-26", "r20307"], have)
    assert not orders.held(["2026-10-27", "r20307"], have) and not orders.held(["2026-10-26", "r1"], have)
