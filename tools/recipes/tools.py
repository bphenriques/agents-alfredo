"""The household's recipes: an MCP server that finds recipes in the Cooklang library and hands dishes and their
groceries to the `cookidoo` program. This file holds its tools and command line."""

import argparse
import asyncio
from typing import Literal, NotRequired, TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from cookbook import CATEGORIES
from server import server
from recipes import library, orders


mcp, tool = server("recipes")


@tool
async def find_recipes(
    words: str,
    folder: Literal[CATEGORIES] | None = None,
    max_minutes: int | None = None,
    difficulty: Literal["easy", "medium", "hard"] | None = None,
    protein: Literal["meat", "fish", "vegetarian"] | None = None,
) -> str:
    """The library's recipes whose name or ingredients hold every word given: a food in any form or language
    config/aisle.conf knows (salmon, salmões and salmão alike), or a word of the name. Pass the user's words as they
    said them: a misspelt word is corrected to the closest one, and the reply says so. When no recipe holds them all,
    for a description such as "algo leve com grão", returns the closest ones instead and says so. Returns their paths,
    for read_recipe, each with its page's link to give the user as is, those named so first.

    folder: one folder to look in, e.g. "Sopas" or "Acompanhamentos".
    max_minutes, difficulty, protein: what every recipe must meet, e.g. protein "vegetarian" for "sem carne nem peixe".
    the words never carry these."""
    if max_minutes is not None and max_minutes <= 0:
        raise ToolError("max_minutes must be a positive number of minutes.")

    def scan():
        read = [library.recipes_in(f) for f in ([folder] if folder else sorted(CATEGORIES))]
        every = [d for found, _ in read for d in found]
        broken = sum(len(b) for _, b in read)
        return [d for d in every if library.fits(d, max_minutes, difficulty, protein)], broken

    def matching(query):
        hits = [
            (not library.holds({**d, "ingredients": []}, query, known), d["id"])
            for d in candidates
            if library.holds(d, query, known)
        ]
        return [ident for _, ident in sorted(hits)]

    known, (candidates, broken) = library.dictionary(), await asyncio.to_thread(scan)
    unread = f"\n{broken} receita(s) com erro ficaram de fora." if broken else ""
    found, note = matching(words), ""
    if not found and (fixed := library.corrected(words, known, candidates)):
        found, note = matching(fixed), f"Sem {words!r}, com {fixed!r}: "
    close = None if found else await asyncio.to_thread(library.closest, words, candidates)
    if close:
        found, note = close, f"Nenhuma com todas as palavras de {words!r}. As mais próximas: "
    if not found:
        asked = library.described(max_minutes, difficulty, protein)
        offline = " A procura por descrição não está disponível agora." if close is None else ""
        return (
            f"Nenhuma receita com {words!r}"
            + (f" em {folder}" if folder else "")
            + (f" ({asked})" if asked else "")
            + "."
            + offline
            + unread
        )
    return (
        "\n".join(
            [
                f"{note}{len(found)} receita(s):",
                *(f"{ident}: {library.page(ident)}" for ident in found[:40]),
                *(["…"] if len(found) > 40 else []),
            ]
        )
        + unread
    )


class Dish(TypedDict):
    recipe: str
    day: NotRequired[str]


@tool
async def add_dishes(dishes: list[Dish]) -> str:
    """Put each Cookidoo dish on its day in Cookidoo's My week, and the groceries of every dish on Cookidoo's shopping
    list, and return the lines to relay as they are. Adds only what is not there yet, so asking again is safe.

    dishes: each with `recipe`, its path as find_recipes gives it, and `day` when the user names one, as they say it
    ("quarta", "29/10"). A recipe not from Cookidoo goes only to the shopping list."""
    if not dishes:
        raise ToolError("Pass at least one dish.")
    return await orders.add(dishes)


@tool
async def add_groceries(items: list[str]) -> str:
    """Put items that are not a dish on Cookidoo's shopping list, and return the lines to relay as they are. Adds only
    what is not there yet, so asking again is safe.

    items: each as the user says it, with its quantity when they give one ("leite", "2 limões")."""
    return await orders.shop(items)


@tool
async def sync_cookidoo() -> str:
    """Copy the household's Cookidoo collection into the recipe library, so new Cookidoo recipes can be found.
    Cookidoo itself is only read. Safe to run any time, and it also runs daily."""
    return "\n".join(["Cookidoo sincronizado:", *(f"- {line}" for line in await orders.cookidoo("sync"))])


def main():
    p = argparse.ArgumentParser(prog="recipes", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="the MCP server, over stdio")
    args = p.parse_args()
    match args.command:
        case "serve":
            mcp.run()


if __name__ == "__main__":
    main()
