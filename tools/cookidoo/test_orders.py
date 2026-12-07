from cookidoo import orders


def test_a_resend_replaces_only_what_the_last_one_added_and_keeps_what_is_ticked():
    have = {"i1": ("cebola 3", False), "i2": ("alho 4 dentes", True), "mine": ("pão", False)}  # i3 removed by hand
    order = {
        "recipes": ["r2", "r3"],
        "items": ["cebola 2", "alho 4 dentes"],
        "sent": {"recipes": ["r1", "r2"], "items": ["i1", "i2", "i3"]},
    }
    assert orders.restock(order, have) == (["r1"], ["i1"], ["r3"], ["cebola 2"], ["i2"])
    assert orders.restock({"recipes": ["r1"], "items": ["sal"], "sent": None}, have) == ([], [], ["r1"], ["sal"], [])


def test_my_week_is_matched_by_day_and_id():
    have = {"2026-10-26": [{"id": "r20307", "name": "Lasanha de atum", "url": "u"}]}
    assert orders.held(["2026-10-26", "r20307"], have)
    assert not orders.held(["2026-10-27", "r20307"], have) and not orders.held(["2026-10-26", "r1"], have)
