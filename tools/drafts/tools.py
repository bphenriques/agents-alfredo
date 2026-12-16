"""Recipe drafts, reviewed in `drafts/` until `promote` moves them into the library (the recipes AGENTS.md has the
lifecycle). Code checks every number the model gives against the source. This file holds its tools and command line."""

import argparse
import json
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Literal

from cookbook import CATEGORIES
from server import Refused, server
from drafts import deadline, drafting, library


mcp, tool = server("drafts")


def attempt(step, *args):
    """A step's reply, within the budget, with a failure of the network, the model or a program as one line."""
    deadline.start()
    try:
        return step(*args)
    except urllib.error.HTTPError as e:
        raise Refused(f"{e.url} answered {e.code} {e.reason}: nothing changed.") from None
    except subprocess.CalledProcessError as e:
        said = (e.stderr or "").strip().splitlines()
        raise Refused(f"{Path(e.cmd[0]).name} failed{f': {said[-1]}' if said else ''}. Nothing changed.") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        raise Refused(f"No answer in time from the page, the model or speech-to-text ({e}): nothing changed.") from None


@tool
def draft_recipe_from_link(url: str) -> str:
    """Draft a recipe from a web page or a YouTube or Instagram link. Takes minutes. Returns the draft's
    summary and its checks, to relay as is."""
    return attempt(drafting.new, url, None)


@tool
def draft_recipe_from_text(text: str, name: str, category: Literal[CATEGORIES]) -> str:
    """Draft a recipe the user described, from `text` in their words. Returns the draft's summary and its checks,
    to relay as is."""
    return attempt(drafting.new, None, text, name, category)


@tool
def draft_aisle() -> str:
    """Draft config/aisle.conf, the shopping list's sections and ingredient names, with the ingredients it lacks.
    Takes minutes. Returns what changed, to relay as is."""
    return attempt(drafting.aisle)


@tool
def promote_draft(name: str, replace: str | None = None) -> str:
    """Move the reviewed draft `name`, or `aisle.conf`, into the library, replacing the library recipe `replace` if
    given. Only after the user approves it in this conversation. Returns what it saved or why not, to relay as is."""
    return attempt(library.promote, name, replace)


def main():
    p = argparse.ArgumentParser(prog="drafts", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="the MCP server, over stdio")
    p.parse_args()
    mcp.run()


if __name__ == "__main__":
    main()
