"""The vdir: one folder per calendar, one iCalendar file per event or task, and the sync that pushes changes."""

import subprocess
import uuid
from datetime import datetime, timezone

import icalendar
from language import matches
from mcp.server.mcpserver.exceptions import ToolError
from server import Refused
from agenda import config


parsed = {}  # each file's contents, with the modification time and size they were read at


def calendars():
    """Each calendar's folder and name, the default first."""
    found = [
        (path, (path / "displayname").read_text().strip() if (path / "displayname").exists() else path.name)
        for path in sorted(config.ROOT.iterdir())
        if path.is_dir() and not path.name.startswith(".")
    ]
    return sorted(found, key=lambda c: c[0].name != config.DEFAULT)


def pick_calendar(name):
    if name is None:
        default = [c for c in calendars() if c[0].name == config.DEFAULT]
        if not default:
            raise Refused(f"Falta a pasta do calendário principal ({config.DEFAULT}): nada mudou.")
        return default[0]
    found = [c for c in calendars() if matches(name, c[1])]
    if len(found) != 1:
        raise ToolError(
            f"{len(found)} calendars match {name!r}. The calendars are: {', '.join(c[1] for c in calendars())}."
        )
    return found[0]


def read(file):
    """A file's contents, parsed again only when it changed: the server lives on, and parsing every file each call
    takes seconds."""
    stat = file.stat()
    seen = (stat.st_mtime_ns, stat.st_size)
    if file not in parsed or parsed[file][0] != seen:
        parsed[file] = (seen, icalendar.Calendar.from_ical(file.read_bytes()))
    return parsed[file][1]


def items():
    """Every event and task file: its path, its calendar's name, and its contents. A file that will not parse, or that
    a sync removed meanwhile, is skipped, so one bad file never hides the rest."""
    for path, name in calendars():
        for file in sorted(path.glob("*.ics")):
            try:
                cal = read(file)
            except (ValueError, FileNotFoundError):
                continue
            yield file, name, cal


def single(cal):
    """The file's one component, or an error for a repeating one, which the user changes in their calendar app."""
    parts = [c for c in cal.walk() if c.name in ("VEVENT", "VTODO")]
    if len(parts) != 1 or any(k in parts[0] for k in ("RRULE", "RDATE", "RECURRENCE-ID")):
        raise Refused("Recorrente: altera na app do calendário.")
    return parts[0]


def suffix(name):
    return "" if name == calendars()[0][1] else f" · {name}"


def save(path, cal):
    """Replaced whole, so the sync never reads half a file. vdirsyncer ignores the .tmp."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(cal.to_ical())
    tmp.replace(path)
    sync()


def delete(path):
    path.unlink()
    sync()


def sync():
    """In the background: the reply never waits on the network, and a failed sync leaves it to the timer. Its stderr
    is the server's, so a failure reaches the log. Its stdout would corrupt the MCP stream."""
    subprocess.Popen(
        [config.SYNC],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        start_new_session=True,
    )


def new_calendar(component):
    cal = icalendar.Calendar()
    cal.add("PRODID", "-//alfredo//agenda//PT")
    cal.add("VERSION", "2.0")
    component.add("UID", str(uuid.uuid4()))
    component.add("DTSTAMP", datetime.now(timezone.utc))
    cal.add_component(component)
    cal.add_missing_timezones()
    return cal


def touch(component):
    for key in ("DTSTAMP", "LAST-MODIFIED"):
        component.pop(key, None)
        component.add(key, datetime.now(timezone.utc))
    sequence = int(component.get("SEQUENCE", 0)) + 1
    component.pop("SEQUENCE", None)
    component.add("SEQUENCE", sequence)


def replace(component, key, value):
    component.pop(key, None)
    if value is not None:
        component.add(key, value)
