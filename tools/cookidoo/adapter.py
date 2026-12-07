"""The only code that knows cookidoo-api: everything else works on the plain data it returns, so a change in Cookidoo
is a change here, and test_cookidoo's contract test catches it."""

import asyncio
import contextlib
import fcntl
from datetime import date

import aiohttp
from cookidoo_api import Cookidoo
from cookidoo_api.helpers import get_localization_options
from cookidoo_api.types import CookidooConfig
from cookidoo import config


COUNTRY, LANGUAGE = "pt", "pt-PT"
LOCALIZATION = None  # set in main(): it reads a bundled file, but through an async API


@contextlib.asynccontextmanager
async def session(login=None):
    """A Cookidoo session: every refresh rotates the token, so two must never overlap.
    Without a login config it resumes from the saved token."""
    if login is None and not config.TOKEN.exists():
        raise RuntimeError("Not signed in to Cookidoo. The user has to run `sudo -u hermes cookidoo login` once.")
    with open(f"{config.TOKEN}.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as http:
            api = Cookidoo(http, cfg=login or CookidooConfig(localization=LOCALIZATION))
            api.on_auth_data_update = lambda _: api.save_token(config.TOKEN)
            if login is None:
                api.load_token(config.TOKEN)
            yield api


def localization():
    return asyncio.run(get_localization_options(country=COUNTRY, language=LANGUAGE))[0]


def recipe_of(d):
    """A Cookidoo recipe as plain data."""
    return {
        "id": d.id,
        "name": d.name,
        "url": d.url,
        "image": d.image,
        "servings": d.serving_size,
        "minutes": round(d.total_time / 60),
        "active": round(d.active_time / 60),
        "difficulty": d.difficulty,
        "categories": [c.name for c in d.categories],
        "ingredients": [{"name": i.name, "amount": i.description} for i in d.ingredients],
        "steps": [{"title": g.title, "texts": [s.formatted_text for s in g.recipe_steps]} for g in d.step_groups],
        "notes": list(d.notes),
        "utensils": list(d.utensils),
    }


def day_of(day):
    """A My week day as plain data: its date and the recipes on it."""
    return day.id, [{"id": r.id, "name": r.name, "url": r.url} for r in day.recipes]


async def collection_recipes(api):
    """The recipes of the household's collection, in full."""
    for count, fetch in (
        (api.count_custom_collections, api.get_custom_collections),
        (api.count_managed_collections, api.get_managed_collections),
    ):
        _, pages = await count()
        for page in range(pages):
            for c in await fetch(page):
                if c.name.casefold() == config.COLLECTION.casefold():
                    return [
                        recipe_of(await api.get_recipe_details(r.id)) for chapter in c.chapters for r in chapter.recipes
                    ]
    raise RuntimeError(f"No Cookidoo collection named {config.COLLECTION!r}.")


async def my_week(api, span):
    """{date: [recipe, ...]} for each day of the span that has any."""
    wanted, found = {d.isoformat() for d in span}, {}
    for anchor in [*span[::7], span[-1]]:
        for day, recipes in map(day_of, await api.get_recipes_in_calendar_week(anchor)):
            if day in wanted and recipes:
                found[day] = recipes
    return found


async def schedule(api, add, remove):
    """My week: [date, id] pairs to take out, then to put in."""
    for day, recipe_id in remove:
        await api.remove_recipe_from_calendar(date.fromisoformat(day), recipe_id)
    for day, recipe_id in add:
        await api.add_recipes_to_calendar(date.fromisoformat(day), [recipe_id])


def item_of(i):
    """A shopping list free-text item as plain data: (id, text, ticked)."""
    return i.id, i.name, i.is_owned


async def additional_items(api):
    """The shopping list's free-text items: {id: (text, ticked)}."""
    return {id: (text, ticked) for id, text, ticked in map(item_of, await api.get_additional_items())}


async def shop(api, recipes, items):
    """The shopping list: Cookidoo recipes with their own ingredients, then free-text items. Returns the items' ids."""
    if recipes:
        await api.add_ingredient_items_for_recipes(recipes)
    return [i.id for i in await api.add_additional_items(items)] if items else []


async def unshop(api, recipes, item_ids):
    if recipes:
        await api.remove_ingredient_items_for_recipes(recipes)
    if item_ids:
        await api.remove_additional_items(item_ids)


async def sign_in(email, password):
    cfg = CookidooConfig(localization=LOCALIZATION, email=email, password=password)
    async with session(login=cfg) as api:
        await api.login()
