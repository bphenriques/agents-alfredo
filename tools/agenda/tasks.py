"""Tasks: whether open, when due, and how one reads to the user."""

from datetime import datetime, timezone

import icalendar
from language import label, matches
from mcp.server.mcpserver.exceptions import ToolError
from server import Refused
from agenda import config, dates, vdir


# Tasks


def tasks():
    for file, name, cal in vdir.items():
        for task in cal.walk("VTODO"):
            yield file, name, task


def task_open(task):
    return str(task.get("STATUS", "NEEDS-ACTION")).upper() not in ("COMPLETED", "CANCELLED")


def task_due(task):
    due = task.get("DUE")
    if due is None:
        return None
    if isinstance(due.dt, datetime):
        return dates.local(due.dt).date()
    return due.dt


def task_due_at(task):
    """The date the task is due, or the local time when it has one."""
    due = task.get("DUE")
    return None if due is None else dates.local(due.dt)


def due_label(due):
    """sex 20/11, or sex 20/11 às 18:00."""
    return f"{label(due.date())} às {due:%H:%M}" if isinstance(due, datetime) else label(due)


def due_note(due):
    if due is None:
        return ""
    day = due.date() if isinstance(due, datetime) else due
    return f" (atrasada desde {label(day)})" if day < dates.today() else f" (até {due_label(due)})"


def task_line(task, name):
    return f"- {task['SUMMARY']}{due_note(task_due_at(task))}{vdir.suffix(name)}"


def due_from(day, time, current=None):
    """A date, or a time on one: a time alone keeps the current day (today without one), a day alone the current
    time."""
    if not time:
        d = dates.resolve(day, future=True)
        return datetime.combine(d, current.time(), config.ZONE) if isinstance(current, datetime) else d
    d = (
        dates.resolve(day, future=True)
        if day
        else current.date()
        if isinstance(current, datetime)
        else current or dates.today()
    )
    due = datetime.combine(d, dates.clock(time), config.ZONE)
    if due < dates.now():
        raise Refused(f"{label(d)} {due:%H:%M} já passou.")
    return due


def set_due(task, due):
    """DUE, and at a time an RFC 5545 alarm then, absolute as every client reads it. Any earlier alarm goes."""
    vdir.replace(task, "DUE", due)
    task.subcomponents = [c for c in task.subcomponents if c.name != "VALARM"]
    if isinstance(due, datetime):
        alarm = icalendar.Alarm()
        alarm.add("ACTION", "DISPLAY")
        alarm.add("DESCRIPTION", str(task["SUMMARY"]))
        alarm.add("TRIGGER", due.astimezone(timezone.utc), parameters={"VALUE": "DATE-TIME"})
        task.add_component(alarm)


def find_task(title, is_open=None):
    """The task called `title`: open or done when `is_open` says, either otherwise."""
    found = [
        (file, name, task)
        for file, name, task in tasks()
        if (is_open is None or task_open(task) == is_open) and matches(title, str(task.get("SUMMARY", "")))
    ]
    if not found:
        kind = {True: "open ", False: "done ", None: ""}[is_open]
        raise ToolError(
            f"No {kind}task matching {title!r}. "
            f"Open tasks: {', '.join(str(t['SUMMARY']) for _, _, t in tasks() if task_open(t)) or 'none'}."
        )
    if len(found) > 1:
        raise ToolError(
            f"{len(found)} tasks match {title!r}: "
            f"{', '.join(str(task['SUMMARY']) for _, _, task in found)}. Ask the user which."
        )
    file, name, _ = found[0]
    cal = vdir.read(file)
    return file, name, cal, vdir.single(cal)
