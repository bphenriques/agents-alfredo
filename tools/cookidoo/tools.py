"""The only program that talks to Cookidoo: sign-in, copying the collection into the recipe library, reading and
changing My week, and sending groceries. Commands print JSON for `meals`, and Cookidoo is written only by `plan` and
`send`.
This file holds its commands."""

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


async def week(start, days):
    """What My week holds for each day of the span: {date: [{id, name, url}, ...]}."""
    async with adapter.session() as api:
        return await adapter.my_week(api, [start + timedelta(n) for n in range(days)])


async def plan(order):
    """My week: {"add": [[date, id], ...], "remove": [...]}, Cookidoo ids. Only what is missing is added and only what
    is there is removed, so a retry changes nothing twice."""
    days = sorted(date.fromisoformat(day) for day, _ in order["add"] + order["remove"])
    async with adapter.session() as api:
        have = (
            await adapter.my_week(api, [days[0] + timedelta(n) for n in range((days[-1] - days[0]).days + 1)])
            if days
            else {}
        )
        add = [p for p in order["add"] if not orders.held(p, have)]
        remove = [p for p in order["remove"] if orders.held(p, have)]
        await adapter.schedule(api, add, remove)
    return {"added": len(add), "removed": len(remove)}


async def send(order):
    """Groceries: {"recipes": [id, ...], "items": [text, ...], "sent": what the last send returned, or null}, Cookidoo
    ids. Returns what is now on the list from this plan: {"recipes": [id, ...], "items": [item id, ...]}."""
    async with adapter.session() as api:
        drop_recipes, drop_items, add_recipes, add_items, ticked = orders.restock(
            order, await adapter.additional_items(api)
        )
        await adapter.unshop(api, drop_recipes, drop_items)
        added = await adapter.shop(api, add_recipes, add_items)
    return {"recipes": order["recipes"], "items": ticked + added}


def main():
    p = argparse.ArgumentParser(prog="cookidoo", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="sign in once and keep only the token")
    sub.add_parser("sync", help="copy the collection into the recipe library")
    w = sub.add_parser("week", help="what My week holds for a span of days")
    w.add_argument("start", type=date.fromisoformat)
    w.add_argument("days", type=int)
    sub.add_parser("plan", help="change My week, read as JSON from stdin")
    sub.add_parser("send", help="send groceries, read as JSON from stdin")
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
            case "week":
                print(json.dumps(asyncio.run(week(args.start, args.days)), ensure_ascii=False))
            case "plan":
                print(json.dumps(asyncio.run(plan(json.load(sys.stdin)))))
            case "send":
                print(json.dumps(asyncio.run(send(json.load(sys.stdin)))))
    except Exception as e:  # one line on stderr for meals to relay, not a traceback
        sys.exit(f"cookidoo {args.command}: {e or type(e).__name__}")


if __name__ == "__main__":
    main()
