"""Days, times and lengths from the user's words, in the calendars' zone."""

from datetime import date, datetime

import language
from language import label
from mcp.server.mcpserver.exceptions import ToolError
from server import Refused
from agenda import config


def today():
    return date.today()


def now():
    return datetime.now(config.ZONE)


def understood(read, *args):
    try:
        return read(*args)
    except language.NotUnderstood as e:
        raise ToolError(str(e)) from None


def resolve(day, future=False):
    """The date `day` names. With `future`, for a change, which a past date cannot be."""
    found = understood(language.day, day, today(), future)
    if future and found < today():
        raise Refused(f"{label(found)} já passou.")
    return found


def clock(text):
    return understood(language.clock, text)


def length(text):
    return understood(language.length, text)


def local(value):
    return value.astimezone(config.ZONE) if isinstance(value, datetime) and value.tzinfo else value


def when(start, end):
    return language.span(local(start), local(end))
