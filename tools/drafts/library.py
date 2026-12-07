"""The library side: finding drafts and recipes, what aisle.conf lacks, and promoting a draft into the library."""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from recipes import AISLE, CATEGORIES, COOK
from server import Refused
from drafts import config, cooklang, deadline


def named(base, name):
    """The recipes in `base`'s folders called `name`, or `<folder>/<name>`, in any case: the share ignores it."""
    want = name.casefold()
    return [
        f for f in sorted(base.glob("*/*.cook")) if want in (f.stem.casefold(), f"{f.parent.name}/{f.stem}".casefold())
    ]


def missing(base):
    """{ingredient: [recipe file, ...]} for each one `config/aisle.conf` lacks, as `cook doctor aisle` reports them."""
    out = subprocess.run(
        [COOK, "doctor", "aisle", "--show-recipes"], cwd=base, capture_output=True, text=True, check=True
    ).stdout
    found = {}
    for line in out.splitlines():
        if m := re.fullmatch(r"  - (.+) \(\d+ recipes?\)", line):
            files = found.setdefault(m[1], [])
        elif line.startswith("      ") and found:
            files.append(line.strip())
    return found


def promote_aisle():
    draft, conf = config.DRAFTS / AISLE, config.LIBRARY / "config" / AISLE
    if not draft.exists():
        raise Refused(f"No draft {draft}")
    with tempfile.TemporaryDirectory() as tmp:  # cook reads config/aisle.conf from the folder it runs in
        Path(tmp, "config").mkdir()
        shutil.copy(draft, Path(tmp, "config", AISLE))
        checked = subprocess.run([COOK, "doctor", "aisle"], cwd=tmp, capture_output=True, text=True)
    if checked.returncode != 0:
        raise Refused(f"The draft has issues, fix them first:\n{checked.stdout}{checked.stderr}")
    backup = conf.exists()
    if backup:
        shutil.copyfile(conf, conf.with_name(f"{AISLE}.bak"))  # the share refuses chmod, which shutil.copy does
    conf.parent.mkdir(exist_ok=True)
    shutil.move(draft, conf)
    previous = f", the previous one as {AISLE}.bak" if backup else ""
    lacking = len(missing(config.LIBRARY))
    return f"Saved {AISLE} in {conf.parent}{previous}. {lacking} ingredients are still missing from it."


def ident(path):
    """A library recipe as plans link it: Pratos/Arroz de pato."""
    return f"{path.parent.name}/{path.stem}"


def relink(old, new):
    """Point the meal plans at a library recipe that moved, through meals, which owns them, and say how many changed."""
    return int(
        subprocess.run(
            [config.MEALS, "relink", ident(old), ident(new)],
            capture_output=True,
            text=True,
            check=True,
            timeout=deadline.left(),
        ).stdout
    )


def promote(name, replace=None):
    if name == AISLE:
        return promote_aisle()
    if len(found := named(config.DRAFTS, name)) != 1:
        raise Refused(
            f"{len(found)} drafts are called {name}: name its folder too"
            if found
            else f"No draft {name} in a folder of {config.DRAFTS}"
        )
    draft = found[0]
    photo, folder = draft.with_name(f"{draft.stem}.jpg"), draft.parent.name
    if folder not in CATEGORIES:
        raise Refused(f"{draft} is in no category: move it into one of {', '.join(f'drafts/{c}/' for c in CATEGORIES)}")
    old = None
    if replace:
        if len(found := named(config.LIBRARY, replace)) != 1:
            raise Refused(f"No single recipe {replace} in {config.LIBRARY} to replace")
        old = found[0]
    if (taken := named(config.LIBRARY, draft.stem)) and taken != [old]:
        raise Refused(f"{taken[0]} exists already: rename the draft first")
    if checks := [line for line in draft.read_text().splitlines() if line.startswith(cooklang.CHECK)]:
        raise Refused(
            f"The draft has {len(checks)} open check(s): resolve each and delete its line first.\n" + "\n".join(checks)
        )
    with tempfile.TemporaryDirectory() as tmp:  # validate scans a folder, and this one holds only the draft
        shutil.copy(draft, tmp)
        checked = subprocess.run([COOK, "doctor", "validate", "--strict", "-b", tmp], capture_output=True, text=True)
    if checked.returncode != 0:
        raise Refused(f"The draft has issues, fix them first:\n{checked.stdout}{checked.stderr}")
    old_photo = old and old.with_name(f"{old.stem}.jpg")
    carried = old and old_photo.exists() and not photo.exists()  # the old photo moves in below
    if found := cooklang.lint(draft):
        cooklang.add_checks(draft, found)
        raise Refused(
            f"The draft needs {len(found)} fix(es), now `{cooklang.CHECK}` lines in it:\n"
            + "\n".join(f"- {f}" for f in found)
        )
    if old:
        shutil.move(old, config.DRAFTS / f"{old.stem}.cook.old")  # the user's undo
        if carried:
            shutil.move(old_photo, photo)
        elif old_photo.exists():  # the draft brings its own photo
            shutil.move(old_photo, config.DRAFTS / f"{old.stem}.jpg.old")
    saved = [f for f in (draft, photo) if f.exists()]
    (config.LIBRARY / folder).mkdir(exist_ok=True)
    for f in saved:
        shutil.move(f, config.LIBRARY / folder / f.name)
    where = config.LIBRARY / folder / draft.name
    lacking = [n for n, files in missing(config.LIBRARY).items() if f"{folder}/{draft.name}" in files]
    hint = f" Not in config/{AISLE}: {', '.join(lacking)}. `draft_aisle` drafts them." if lacking else ""
    if old:
        try:
            plans = relink(old, where) if ident(old) != ident(where) else 0
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            raise Refused(f"Saved {where}, but the plans still link {ident(old)}: relinking them failed.") from None
        hint = f" It replaces {ident(old)}, now drafts/{old.stem}.cook.old, and {plans} plan(s) were relinked.{hint}"
    return f"Saved {' and '.join(f.name for f in saved)} in {config.LIBRARY / folder}.{hint}"
