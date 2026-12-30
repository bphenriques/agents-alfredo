import asyncio
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

import cookidoo.library
from cookidoo.conftest import LASANHA
from recipes import tools

from .conftest import page


def test_find_recipes_corrects_a_typo_and_says_so(library_dir):
    (library_dir / "Pratos" / "Esparguete à bolonhesa.cook").write_text(
        "---\nservings: 4\n---\n\n@esparguete{500%g}.\n\nCozer.\n"
    )
    assert asyncio.run(
        tools.find_recipes("esparguette")
    ) == "Sem 'esparguette', com 'esparguete': 1 receita(s):\n" + page("Pratos/Esparguete à bolonhesa")


def test_find_recipes_lists_those_named_first(library_dir):
    (library_dir / "Pratos" / "Salmão no forno.cook").write_text(
        "---\nservings: 2\n---\n\n@salmão{2%lombos}.\n\nAssar.\n"
    )
    (library_dir / "Sopas" / "Sopa de peixe.cook").write_text(
        "---\nservings: 4\n---\n\n@salmon{200%g}, @alho{1%dentes}.\n\nCozer.\n"
    )
    (library_dir / "config").mkdir()
    (library_dir / "config" / "aisle.conf").write_text("[peixaria]\nsalmão|salmon|salmões\n")
    assert asyncio.run(tools.find_recipes("salmões")) == "2 receita(s):\n" + page(
        "Pratos/Salmão no forno"
    ) + "\n" + page("Sopas/Sopa de peixe")
    assert asyncio.run(tools.find_recipes("salmão", "Sopas")) == "1 receita(s):\n" + page("Sopas/Sopa de peixe")
    assert (
        asyncio.run(tools.find_recipes("lagosta"))
        == "Nenhuma receita com 'lagosta'. A procura por descrição não está disponível agora."
    )  # the reranker is offline here


def test_find_recipes_says_how_many_recipes_it_could_not_read(library_dir):
    (library_dir / "Pratos" / "Bacalhau com natas.cook").chmod(0)
    assert asyncio.run(tools.find_recipes("frango")) == (
        "1 receita(s):\n" + page("Pratos/Frango assado") + "\n1 receita(s) com erro ficaram de fora."
    )


def test_a_description_returns_the_closest_recipes_and_says_so(library_dir, reranker):
    _, scores = reranker
    scores |= {"Sopa de legumes": 0.9, "Frango assado": 0.6, "Bolo de iogurte": 0.2}  # the cake is below the bar
    assert asyncio.run(tools.find_recipes("algo leve")) == (
        "Nenhuma com todas as palavras de 'algo leve'. As mais próximas: 2 receita(s):\n"
        + page("Sopas/Sopa de legumes")
        + "\n"
        + page("Pratos/Frango assado")
    )


def test_words_that_match_never_reach_the_reranker(library_dir, reranker):
    seen, _ = reranker
    assert asyncio.run(tools.find_recipes("frango")) == "1 receita(s):\n" + page("Pratos/Frango assado")
    assert seen == []


def test_limits_and_protein_apply_to_every_recipe(library_dir, reranker):
    seen, scores = reranker
    scores |= {"Frango assado": 0.9, "Bacalhau com natas": 0.9, "Sopa de legumes": 0.9}
    assert asyncio.run(tools.find_recipes("alho", protein="fish")) == "1 receita(s):\n" + page(
        "Pratos/Bacalhau com natas"
    )
    assert asyncio.run(tools.find_recipes("jantar quente", max_minutes=50, protein="vegetarian")).endswith(
        page("Sopas/Sopa de legumes")
    )
    assert [d.split(" (")[0] for d in seen] == [
        "Bolo de iogurte",
        "Sopa de legumes",
    ]  # the 60-minute chicken was never sent
    assert seen[1] == "Sopa de legumes (Sopas). 40 min. Dificuldade: easy. Ingredientes: cenoura, alho."


def test_no_reranker_means_nothing_found(library_dir):
    assert (
        asyncio.run(tools.find_recipes("algo leve", max_minutes=20, protein="vegetarian"))
        == "Nenhuma receita com 'algo leve' (até 20 min, vegetariano)."
    )


def test_a_cookidoo_dish_goes_to_my_week_and_the_shopping_list(library_dir, fake_cookidoo, monday):
    cookidoo.library.apply([LASANHA], {})
    order = fake_cookidoo(week=1, recipes=1)
    said = asyncio.run(tools.add_dishes([{"recipe": "Pratos/Lasanha de atum", "day": "quarta"}]))
    assert order() == {"week": [["2026-10-28", "r20307"]], "recipes": ["r20307"], "items": []}
    assert said == "No My week: Lasanha de atum na qua 28/10.\nNa lista de compras: ingredientes de Lasanha de atum."


def test_a_library_dish_goes_only_to_the_shopping_list(library_dir, fake_cookidoo, monday):
    order = fake_cookidoo(items=3)
    said = asyncio.run(tools.add_dishes([{"recipe": "Frango assado", "day": "quarta"}]))
    assert order()["week"] == order()["recipes"] == []
    assert sorted(order()["items"]) == ["alho 2 dentes", "batatas 500 g", "frango 1 kg"]
    assert said == (
        "Na lista de compras: 3 artigo(s) de Frango assado.\n"
        "Só as receitas do Cookidoo vão para o My week: Frango assado não."
    )


def test_asking_again_says_what_was_there_already(library_dir, fake_cookidoo, monday):
    cookidoo.library.apply([LASANHA], {})
    fake_cookidoo(items=1)
    said = asyncio.run(
        tools.add_dishes([{"recipe": "Pratos/Lasanha de atum", "day": "quarta"}, {"recipe": "Pratos/Frango assado"}])
    )
    assert said.endswith("Já lá estavam: 1 prato(s) no My week, 1 receita(s) na lista, 2 artigo(s) na lista.")


def test_loose_groceries_go_to_the_shopping_list_as_said(fake_cookidoo):
    order = fake_cookidoo(items=1)
    said = asyncio.run(tools.add_groceries(["leite", " 2 limões ", "", "leite"]))
    assert order() == {"week": [], "recipes": [], "items": ["leite", "2 limões", "leite"]}
    assert said == "Na lista de compras: leite, 2 limões.\nJá lá estavam: 1 artigo(s) na lista."


def test_no_groceries_is_an_error_for_the_model(fake_cookidoo):
    with pytest.raises(ToolError, match="at least one item"):
        asyncio.run(tools.add_groceries([" "]))


def test_cookidoo_unreachable_reaches_the_model(library_dir, fake_cookidoo, tmp_path):
    fake_cookidoo()
    (tmp_path / "fail").touch()
    with pytest.raises(ToolError, match="Not signed in"):
        asyncio.run(tools.add_dishes([{"recipe": "Pratos/Frango assado"}]))


def test_the_server_starts_and_offers_its_tools():
    async def listed():
        server = StdioServerParameters(command=sys.executable, args=["-m", "recipes.tools", "serve"])
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return {t.name for t in (await session.list_tools()).tools}

    assert asyncio.run(listed()) == {"find_recipes", "add_dishes", "add_groceries", "sync_cookidoo"}
