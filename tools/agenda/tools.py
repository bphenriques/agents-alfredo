"""The household's calendars and tasks: an MCP server over the vdir the host keeps in sync, one folder per calendar
and one iCalendar file per event or task. This file holds its tools and command line."""

import argparse
import asyncio
from datetime import date, datetime, timedelta, timezone

import icalendar
import language
from language import label
from mcp.server.mcpserver.exceptions import ToolError
from server import confirm, server
from agenda import config, dates, events, tasks, vdir


mcp, tool = server("agenda")


@tool
def list_events(day: str | None = None, days: int | None = None) -> str:
    """The events and the open tasks due in every calendar, today by default. `day` is 2026-11-19 or the user's own
    words: a day ("hoje", "quinta", "29/11") or a week ("esta semana", "próxima semana", "fim de semana"). `days` only
    to cover more days from a single day."""
    first, last = (
        dates.understood(language.period, day, dates.today()) if day else (dates.today(), dates.today() + timedelta(1))
    )
    last = first + timedelta(days) if days else last
    by_day = {}
    for _, name, _, event in events.occurrences(first, last):
        start = dates.local(event.start).date() if isinstance(event.start, datetime) else event.start
        by_day.setdefault(max(start, first), []).append(
            (dates.local(event.start).isoformat(), events.event_line(event, name))
        )
    for _, name, task in tasks.tasks():
        due = tasks.task_due(task)
        if (
            tasks.task_open(task)
            and due
            and (first <= due < last or due < dates.today() and first <= dates.today() < last)
        ):
            late = f", atrasada desde {label(due)}" if due < dates.today() else ""
            by_day.setdefault(max(due, dates.today()), []).append(
                ("~", f"- {task['SUMMARY']} (tarefa{late}){vdir.suffix(name)}")
            )
    if not by_day:
        one_day = last - first == timedelta(1)
        return (
            f"Nada para {language.heading(first, dates.today())}."
            if one_day
            else f"Nada de {label(first)} a {label(last - timedelta(1))}."
        )
    return "\n\n".join(
        f"{language.heading(d, dates.today())}\n" + "\n".join(line for _, line in sorted(by_day[d]))
        for d in sorted(by_day)
    )


@tool
def add_event(
    title: str, day: str, time: str | None = None, duration: str | None = None, calendar: str | None = None
) -> str:
    """Add an event. `day` is 2026-11-19 or the user's words ("quinta"), `time` 15:30 or theirs ("15h"). No time
    makes it a whole day. `duration` ("1h30") defaults to an hour. `calendar` only when the user names one."""
    path, name = vdir.pick_calendar(calendar)
    d = dates.resolve(day, future=True)
    event = icalendar.Event()
    event.add("SUMMARY", title)
    if time:
        start = datetime.combine(d, dates.clock(time), config.ZONE)
        event.add("DTSTART", start)
        event.add("DTEND", start + (dates.length(duration) if duration else events.EVENT_LENGTH))
    elif duration:
        raise ToolError("A duration needs a time: ask the user when it starts.")
    else:
        event.add("DTSTART", d)
        event.add("DTEND", d + timedelta(1))
    cal = vdir.new_calendar(event)
    vdir.save(path / f"{event['UID']}.ics", cal)
    return f"Adicionado: {title}, {dates.when(event.start, event.end)}{vdir.suffix(name)}."


@tool
def edit_event(
    title: str,
    day: str,
    new_title: str | None = None,
    new_day: str | None = None,
    new_time: str | None = None,
    new_duration: str | None = None,
    confirmed: bool = False,
) -> str:
    """Change the event called `title` on `day`. Returns a question: relay it, and only after the user says yes call
    again with the same arguments and `confirmed` true."""
    file, name, cal, _ = events.find_event(title, dates.resolve(day))
    event = vdir.single(cal)
    if not (new_title or new_day or new_time or new_duration):
        raise ToolError("Nothing to change: pass new_title, new_day, new_time or new_duration.")
    start, end = event.start, event.end
    target = (
        dates.resolve(new_day, future=True)
        if new_day
        else (dates.local(start).date() if isinstance(start, datetime) else start)
    )
    if new_time:
        new_start = datetime.combine(target, dates.clock(new_time), config.ZONE)
        new_end = new_start + (
            dates.length(new_duration)
            if new_duration
            else (end - start if isinstance(start, datetime) else events.EVENT_LENGTH)
        )
    elif isinstance(start, datetime):
        new_start = datetime.combine(target, dates.local(start).time(), config.ZONE)
        new_end = new_start + (dates.length(new_duration) if new_duration else end - start)
    elif new_duration:
        raise ToolError("A whole-day event has no duration: ask the user for a time too.")
    else:
        new_start, new_end = target, target + (end - start)
    new_name = new_title or str(event["SUMMARY"])
    title_now, was, will = str(event["SUMMARY"]), dates.when(start, end), dates.when(new_start, new_end)
    after = f"{new_name}, {will}"
    if not confirm(("edit_event", str(file), after), confirmed):
        change = f"{title_now} de {was} para {will}" if new_name == title_now else f"{title_now}, {was}, para {after}"
        return f"Mudo {change}{vdir.suffix(name)}?"
    vdir.replace(event, "SUMMARY", new_name)
    vdir.replace(event, "DURATION", None)
    vdir.replace(event, "DTSTART", new_start)
    vdir.replace(event, "DTEND", new_end)
    vdir.touch(event)
    cal.add_missing_timezones()
    vdir.save(file, cal)
    return f"Alterado: {after}{vdir.suffix(name)}."


@tool
def remove_event(title: str, day: str, confirmed: bool = False) -> str:
    """Remove the event called `title` on `day`. Returns a question: relay it, and only after the user says yes call
    again with the same arguments and `confirmed` true."""
    file, name, cal, _ = events.find_event(title, dates.resolve(day))
    event = vdir.single(cal)
    what = f"{event['SUMMARY']}, {dates.when(event.start, event.end)}{vdir.suffix(name)}"
    if not confirm(("remove_event", str(file)), confirmed):
        return f"Removo {what}?"
    vdir.delete(file)
    return f"Removido: {what}."


@tool
def list_tasks() -> str:
    """The open tasks, soonest due first."""
    open_tasks = [
        (tasks.task_due(t) or date.max, tasks.task_line(t, name)) for _, name, t in tasks.tasks() if tasks.task_open(t)
    ]
    if not open_tasks:
        return "Sem tarefas por fazer."
    return "\n".join(line for _, line in sorted(open_tasks))


@tool
def add_task(title: str, due: str | None = None, time: str | None = None) -> str:
    """Add a task. `due`, only when the user gives one, is 2026-11-20 or their words ("sexta", "29/11"). `time`, 18:00
    or theirs ("18h"), makes it a reminder then, today when no `due`."""
    path, name = vdir.pick_calendar(None)
    task = icalendar.Todo()
    task.add("SUMMARY", title)
    task.add("STATUS", "NEEDS-ACTION")
    if due or time:
        tasks.set_due(task, tasks.due_from(due, time))
    cal = vdir.new_calendar(task)
    vdir.save(path / f"{task['UID']}.ics", cal)
    return f"Tarefa adicionada: {tasks.task_line(task, name)[2:]}."


@tool
def edit_task(
    title: str,
    new_title: str | None = None,
    new_due: str | None = None,
    new_time: str | None = None,
    confirmed: bool = False,
) -> str:
    """Change the open task called `title`, and `new_time` sets its reminder. Returns a question: relay it, and only
    after
    the user says yes call again with the same arguments and `confirmed` true."""
    if not (new_title or new_due or new_time):
        raise ToolError("Nothing to change: pass new_title, new_due or new_time.")
    file, name, cal, task = tasks.find_task(title, is_open=True)
    before = tasks.task_line(task, name)[2:]
    current = tasks.task_due_at(task)
    due = tasks.due_from(new_due, new_time, current) if new_due or new_time else current
    new_name = new_title or str(task["SUMMARY"])
    after = f"{new_name}{tasks.due_note(due)}{vdir.suffix(name)}"
    if not confirm(("edit_task", str(file), after), confirmed):
        if new_name == str(task["SUMMARY"]):
            return f"Mudo a data de {new_name} para {tasks.due_label(due)}?"
        return f"Mudo a tarefa {before} para {after}?"
    vdir.replace(task, "SUMMARY", new_name)
    if due != current:
        tasks.set_due(task, due)
    vdir.touch(task)
    vdir.save(file, cal)
    return f"Tarefa alterada: {after}."


@tool
def complete_task(title: str) -> str:
    """Mark the open task called `title` as done."""
    file, name, cal, task = tasks.find_task(title, is_open=True)
    vdir.replace(task, "STATUS", "COMPLETED")
    vdir.replace(task, "COMPLETED", datetime.now(timezone.utc))
    vdir.replace(task, "PERCENT-COMPLETE", 100)
    vdir.touch(task)
    vdir.save(file, cal)
    return f"Feito: {task['SUMMARY']}."


@tool
def reopen_task(title: str) -> str:
    """Mark the done task called `title` as not done again."""
    file, name, cal, task = tasks.find_task(title, is_open=False)
    vdir.replace(task, "STATUS", "NEEDS-ACTION")
    vdir.replace(task, "COMPLETED", None)
    vdir.replace(task, "PERCENT-COMPLETE", None)
    vdir.touch(task)
    vdir.save(file, cal)
    return f"Reaberta: {tasks.task_line(task, name)[2:]}."


@tool
def remove_task(title: str, confirmed: bool = False) -> str:
    """Remove the task called `title`, open or done. Returns a question: relay it, and only after the user says yes
    call again with the same arguments and `confirmed` true."""
    file, name, cal, task = tasks.find_task(title)
    what = tasks.task_line(task, name)[2:]
    if not confirm(("remove_task", str(file)), confirmed):
        return f"Removo a tarefa {what}?"
    vdir.delete(file)
    return f"Tarefa removida: {what}."


def main():
    p = argparse.ArgumentParser(prog="agenda", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="the MCP server, over stdio")
    sub.add_parser("list", help="print today's events and the open tasks")
    match p.parse_args().command:
        case "serve":
            mcp.run()
        case "list":
            print(asyncio.run(list_events()), asyncio.run(list_tasks()), sep="\n\n")


if __name__ == "__main__":
    main()
