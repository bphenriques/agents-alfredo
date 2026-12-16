"""Reading a recipe from its source: a web page, a video's caption and speech, or the user's words."""

import html as markup
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from recipe_scrapers import scrape_html
from cookbook import CATEGORIES, LEVELS
from server import Refused
from drafts import config, cooklang, deadline, model


MAX_IMAGE = 10 * 2**20
MAX_PAGE = 30000  # characters of a page's text the model reads

VIDEO_HOSTS = ("instagram.com", "youtube.com", "youtu.be")
UA = {"User-Agent": "Mozilla/5.0"}


def first(*getters):
    """The first getter that returns a value. Scrapers raise on fields a page lacks."""
    for get in getters:
        try:
            if value := get():
                return value
        except Exception:
            pass
    return None


def from_page(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=deadline.left()) as r:
        html = r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
    try:
        s = scrape_html(html, org_url=url, supported_only=False)
    except Exception:
        raise Refused("No recipe here: the page has no recipe data.")
    lines = first(s.ingredients, lambda: s.schema.ingredients()) or []
    steps = first(s.instructions_list, lambda: s.schema.instructions().split("\n")) or []
    servings = first(s.yields, lambda: s.schema.yields())
    digits = re.findall(r"\d+", str(servings)) if servings else []
    recipe = {
        "title": first(s.title),
        "author": first(s.author),
        "image": first(s.image),
        "servings": int(digits[0]) if digits else None,
        "time": first(s.total_time),
        "prep": first(s.prep_time),
        "cook": first(s.cook_time),
        # Without the "Passo 1" labels some pages give as steps.
        "steps": [x.strip() for x in steps if x.strip() and not re.fullmatch(r"\w+ \d+", x.strip())],
        "evidence": None,
        "notes": [],
    }
    listed = "\n".join(f"- {line}" for line in lines)
    reply = model.ask_model(
        f"Recipe: {recipe['title']}\nIngredient lines:\n{listed}\n\n"
        'Give the dish\'s name (no site name, no "recipe"), its category and difficulty, and, for each line in '
        f"order, the ingredients it names (usually one).\n{model.RULES}",
        {
            "type": "object",
            "required": ["name", "category", "difficulty", "lines"],
            "properties": {
                "name": {"type": "string"},
                "category": {"enum": list(CATEGORIES)},
                "difficulty": {"enum": list(LEVELS)},
                "lines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["ingredients"],
                        "properties": {"ingredients": {"type": "array", "items": model.INGREDIENT}},
                    },
                },
            },
        },
    )
    split = reply.pop("lines")
    numbered = "\n".join(f"{i}. {x}" for i, x in enumerate(recipe["steps"], 1))
    unlisted = model.ask_model(
        f"Ingredient list:\n{listed}\n\nSteps:\n{numbered}\n\n"
        "Which foods do the steps add that the ingredient list does not name at all? Not water, salt or pepper, "
        'not a food the list names in other words, not a mix of listed ones ("the spices", "the sauce"). '
        "Empty when there are none.",
        {
            "type": "object",
            "required": ["unlisted"],
            "properties": {"unlisted": {"type": "array", "items": {"type": "string"}}},
        },
    )["unlisted"]
    if unlisted:  # a stale ingredient list: the page's text is the source, its recipe data still names the dish
        found = from_text(visible(html)[:MAX_PAGE])
        found["notes"].append(
            f"the page's recipe data lacks {', '.join(unlisted)}, which its steps use: drafted from the page's text"
        )
        return found | reply | {"author": recipe["author"], "image": recipe["image"]}
    if len(split) == len(lines):
        ingredients = [x | {"line": line} for line, group in zip(lines, split) for x in group["ingredients"]]
    else:
        recipe["notes"].append(
            f"{len(lines)} ingredient lines came back as {len(split)}: check the list against the source"
        )
        ingredients = [x | {"line": None} for group in split for x in group["ingredients"]]
        recipe["evidence"] = "\n".join(lines)
    return recipe | reply | {"ingredients": ingredients}


def visible(html):
    """A page's text, one line per element, without its scripts and styles."""
    text = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>|<[^>]+>", "\n", html)
    return re.sub(r"\s*\n\s*", "\n", markup.unescape(text)).strip()


def from_video(url):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                config.YT_DLP,
                "--quiet",
                "--no-warnings",
                "--format",
                "bestaudio/best",
                "--output",
                f"{tmp}/audio.%(ext)s",
                "--print-to-file",
                "%(description|)s",
                f"{tmp}/caption.txt",
                "--print-to-file",
                "%(thumbnail|)s",
                f"{tmp}/thumbnail.txt",
                url,
            ],
            check=True,
            timeout=deadline.left(),
        )
        caption = Path(tmp, "caption.txt").read_text().strip()
        image = Path(tmp, "thumbnail.txt").read_text().strip() or None
        audio = next(Path(tmp).glob("audio.*"), None)
        heard = (
            subprocess.run(
                [
                    config.CURL,
                    "--silent",
                    "--show-error",
                    "--fail",
                    "--form",
                    f"file=@{audio}",
                    "--form",
                    "response_format=text",
                    config.SPEECH_URL,
                ],
                capture_output=True,
                text=True,
                timeout=deadline.left(),
            )
            if audio
            else None
        )
    transcript = heard.stdout.strip() if heard and heard.returncode == 0 else ""
    heard_text = f"Caption:\n{caption or '(none)'}\n\nTranscript:\n{transcript or '(no speech)'}"
    try:
        recipe = from_text(heard_text)
    except Refused:  # what the video said, so the user sees why
        raise Refused(f"No recipe here.\n\n{heard_text}") from None
    if heard is None:
        recipe["notes"].append("the video has no audio: only the caption was read")
    elif heard.returncode != 0:
        recipe["notes"].append("the transcription failed (speech-to-text unreachable): only the caption was read")
    recipe["notes"].append("the steps were written by the model from the transcript")
    if image:
        recipe["notes"].append("photo: the video's cover, confirm it shows the dish or replace the .jpg")
    recipe["notes"] += [
        f"the caption links to {link}: a recipe page there is the better source"
        for link in re.findall(r"https?://\S+", caption)
    ]
    return recipe | {"image": image}


def from_text(text):
    """A recipe from free text: a video's caption and transcript, or one the user gave."""
    reply = model.ask_model(
        f"{text}\n\nIf this holds a recipe, give its name, category, difficulty, servings and total minutes (0 when "
        "unsaid), every ingredient, and the steps in the source's language, close to its words. Keep a word you are "
        f"unsure of as written. If there is no recipe, set recipe to false.\n{model.RULES}",
        {
            "type": "object",
            "required": ["recipe", "name", "category", "difficulty", "servings", "time", "ingredients", "steps"],
            "properties": {
                "recipe": {"type": "boolean"},
                "name": {"type": "string"},
                "category": {"enum": list(CATEGORIES)},
                "difficulty": {"enum": list(LEVELS)},
                "servings": {"type": "integer"},
                "time": {"type": "integer"},
                "ingredients": {"type": "array", "items": model.INGREDIENT},
                "steps": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
    if not reply.pop("recipe"):
        raise Refused("No recipe here.")
    notes = []
    for field in ("servings", "time"):
        if reply[field] and reply[field] not in cooklang.numbers(text):
            notes.append(f"the source does not say {field} {reply[field]}, left out")
            reply[field] = 0
    return reply | {
        "ingredients": [x | {"line": None} for x in reply["ingredients"]],
        "title": None,
        "author": None,
        "image": None,
        "servings": reply["servings"] or None,
        "time": reply["time"] or None,
        "prep": None,
        "cook": None,
        "evidence": text,
        "notes": notes,
    }


def save_photo(url, path):
    """Whether the photo at `url` is now `path`, as a JPEG."""
    try:
        if urlparse(url).scheme not in ("http", "https"):  # urllib would read a file:// one
            return False
        with tempfile.NamedTemporaryFile() as f:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=deadline.left()) as r:
                data = r.read(MAX_IMAGE + 1)
            if len(data) > MAX_IMAGE:
                return False
            f.write(data)
            f.flush()
            subprocess.run([config.MAGICK, f.name, str(path)], check=True, capture_output=True, timeout=deadline.left())
        return True
    except (OSError, subprocess.SubprocessError):
        return False
