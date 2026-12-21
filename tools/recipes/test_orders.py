import pytest
from mcp.server.mcpserver.exceptions import ToolError

from server import Refused
from recipes import orders


def test_a_recipe_is_found_by_its_path_or_its_name_alone(library_dir):
    assert orders.recipe("Pratos/Frango assado") == library_dir / "Pratos" / "Frango assado.cook"
    assert orders.recipe("frango ASSADO") == library_dir / "Pratos" / "Frango assado.cook"
    with pytest.raises(ToolError, match="0 recipes are called 'Frango'"):
        orders.recipe("Frango")


def test_a_recipe_outside_the_library_is_refused(library_dir):
    (library_dir.parent / "outside.cook").write_text("@sal{}.\n")
    with pytest.raises(ToolError, match="is not in the recipe library"):
        orders.recipe("../outside")


def test_a_day_is_today_or_later(monday):
    assert orders.day("quarta") == "2026-10-28"
    assert orders.day("hoje") == "2026-10-26"
    with pytest.raises(Refused, match="dom 25/10 já passou"):
        orders.day("2026-10-25")
    with pytest.raises(ToolError, match="is not a day"):
        orders.day("depressa")


def test_groceries_sum_and_follow_the_library_s_cook_config(library_dir):
    (library_dir / "Pratos" / "Puré.cook").write_text("---\nservings: 2\n---\n\n@batata{2}, @sal{}.\n\nCozer.\n")
    (library_dir / "config").mkdir()
    (library_dir / "config" / "aisle.conf").write_text("[legumes]\nbatata|batatas\n")
    (library_dir / "config" / "pantry.conf").write_text("[despensa]\nalho = {}\nsal = {}\n")
    paths = [library_dir / "Pratos" / "Frango assado.cook", library_dir / "Pratos" / "Puré.cook"]
    assert sorted(orders.groceries(paths)) == ["batata 2, 500 g", "frango 1 kg"]
    assert orders.groceries([]) == []
