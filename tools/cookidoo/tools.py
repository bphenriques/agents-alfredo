"""The only program that talks to Cookidoo: sign-in, copying the collection into the recipe library, and adding
dishes to My week and groceries to the shopping list. Commands print JSON for `recipes`, and only `add` writes to
Cookidoo. This file holds its commands."""

import argparse
import asyncio
import getpass
import json
import os
import sys
from datetime import date, timedelta

import aiohttp
from cookidoo import adapter, config, library, orders, photos


async def sync():
    """Read the household's Cookidoo collection (Cookidoo is never written) and copy it into the library."""
    async with adapter.session() as api:
        recipes = await adapter.collection_recipes(api)
    async with aiohttp.ClientSession() as http:
        images = await photos.photos(http, recipes)
    return library.apply(recipes, images)


async def add(order):
    """{"week": [[date, id], ...], "recipes": [id, ...], "items": [text, ...]}: dishes for My week, Cookidoo recipes
    for the shopping list and free-text items for it. Adds only what Cookidoo lacks and returns how many of each."""
    days = sorted(date.fromisoformat(day) for day, _ in order["week"])
    async with adapter.session() as api:
        week = (
            await adapter.my_week(api, [days[0] + timedelta(n) for n in range((days[-1] - days[0]).days + 1)])
            if days
            else {}
        )
        pairs, recipes, items = orders.missing(
            order, week, await adapter.listed(api), await adapter.additional_items(api)
        )
        await adapter.schedule(api, pairs)
        await adapter.shop(api, recipes, items)
    return {"week": len(pairs), "recipes": len(recipes), "items": len(items)}


def main():
    p = argparse.ArgumentParser(prog="cookidoo", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="sign in once and keep only the token")
    sub.add_parser("sync", help="copy the collection into the recipe library")
    sub.add_parser("add", help="add dishes to My week and groceries to the shopping list, read as JSON from stdin")
    args = p.parse_args()

    os.umask(0o077)
    try:
        adapter.LOCALIZATION = adapter.localization()
        match args.command:
            case "login":
                asyncio.run(adapter.sign_in(input("Cookidoo email: "), getpass.getpass("Cookidoo password: ")))
                print(f"Signed in, token at {config.TOKEN}")
            case "sync":
                print(json.dumps(asyncio.run(sync()), ensure_ascii=False))
            case "add":
                print(json.dumps(asyncio.run(add(json.load(sys.stdin)))))
    except Exception as e:  # one line on stderr for recipes to relay, not a traceback
        sys.exit(f"cookidoo {args.command}: {e or type(e).__name__}")


if __name__ == "__main__":
    main()
