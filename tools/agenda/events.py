"""Events: finding them in a span or by title, and how one reads to the user."""

from datetime import datetime, timedelta

import recurring_ical_events
from language import label, matches
from mcp.server.mcpserver.exceptions import ToolError
from agenda import config, dates, vdir


EVENT_LENGTH = timedelta(hours=1)  # an event given a time but no duration


# Events


def occurrences(first, last):
    """The events from the start of local day `first` to that of `last`, whatever zone they were stored in."""
    start, end = (datetime.combine(d, datetime.min.time(), config.ZONE) for d in (first, last))
    for file, name, cal in vdir.items():
        for event in recurring_ical_events.of(cal).between(start, end):
            yield file, name, cal, event


def find_event(title, day):
    on_day = list(occurrences(day, day + timedelta(1)))
    found = [o for o in on_day if matches(title, str(o[3].get("SUMMARY", "")))]
    if not found:
        listed = ", ".join(str(o[3].get("SUMMARY", "")) for o in on_day) or "nothing"
        raise ToolError(f"No event matching {title!r} on {label(day)}. That day has: {listed}.")
    if len(found) > 1:
        raise ToolError(
            f"{len(found)} events match {title!r} on {label(day)}: "
            f"{', '.join(str(o[3]['SUMMARY']) for o in found)}. Ask the user which."
        )
    return found[0]


def event_line(event, name):
    """- 15:00–16:00 Dentista (Rua Augusta 120), or - Feriado (dia todo)."""
    start, end = event.start, event.end
    notes = [str(event["LOCATION"])] if event.get("LOCATION") else []
    if not isinstance(start, datetime):
        notes.insert(0, f"até {label(end - timedelta(1))}" if end - start > timedelta(1) else "dia todo")
    hours = f"{dates.local(start):%H:%M}–{dates.local(end):%H:%M} " if isinstance(start, datetime) else ""
    return f"- {hours}{event.get('SUMMARY', '')}{f' ({', '.join(notes)})' if notes else ''}{vdir.suffix(name)}"
