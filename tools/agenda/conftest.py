"""What the agenda tests share: fixtures, sample data and helpers."""

import asyncio
from datetime import date, datetime

import icalendar
import pytest

import server
from agenda import config, dates, vdir

TODAY = date(2026, 11, 17)  # a Tuesday
synced = []  # each sync the tools started


def ics(*components):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n" + "".join(components) + "END:VCALENDAR\r\n"


def event(uid, summary, start, end, extra=""):
    return (
        f"BEGIN:VEVENT\r\nUID:{uid}\r\nDTSTAMP:20261101T000000Z\r\n{start}\r\n{end}\r\nSUMMARY:{summary}\r\n"
        f"{extra}END:VEVENT\r\n"
    )


def todo(uid, summary, extra=""):
    return f"BEGIN:VTODO\r\nUID:{uid}\r\nDTSTAMP:20261101T000000Z\r\nSUMMARY:{summary}\r\n{extra}END:VTODO\r\n"


@pytest.fixture
def calendars_dir(tmp_path, monkeypatch):
    """Two calendars: the default one holds events and tasks, the shared one has an emoji in its name."""
    personal, shared = tmp_path / "personal", tmp_path / "shared"
    for folder, name in ((personal, "Calendário + Tarefas"), (shared, "Casa 🏠 Partilhado")):
        folder.mkdir()
        (folder / "displayname").write_text(name)
    files = {
        personal / "dentista.ics": ics(
            event(
                "dentista",
                "Dentista",
                "DTSTART;TZID=Europe/Lisbon:20261119T150000",
                "DTEND;TZID=Europe/Lisbon:20261119T160000",
                "LOCATION:Rua Augusta 120\r\n",
            )
        ),
        personal / "ginasio.ics": ics(
            event(
                "ginasio",
                "Ginásio",
                "DTSTART;TZID=Europe/Lisbon:20261102T070000",
                "DTEND;TZID=Europe/Lisbon:20261102T080000",
                "RRULE:FREQ=WEEKLY;BYDAY=MO,TH\r\n",
            )
        ),
        personal / "feriado.ics": ics(
            event("feriado", "Feriado", "DTSTART;VALUE=DATE:20261208", "DTEND;VALUE=DATE:20261209")
        ),
        personal / "luz.ics": ics(todo("luz", "Pagar a luz", "DUE;VALUE=DATE:20261120\r\nSTATUS:NEEDS-ACTION\r\n")),
        personal / "pao.ics": ics(todo("pao", "Comprar pão")),
        personal / "seguro.ics": ics(todo("seguro", "Rever o seguro", "DUE;VALUE=DATE:20261110\r\n")),
        personal / "mae.ics": ics(todo("mae", "Ligar à mãe", "STATUS:COMPLETED\r\n")),
        shared / "jantar.ics": ics(
            event("jantar", "Jantar com amigos", "DTSTART:20261119T200000Z", "DTEND:20261119T220000Z")
        ),
    }
    for path, text in files.items():
        path.write_text(text)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DEFAULT", "personal")
    monkeypatch.setattr(dates, "today", lambda: TODAY)
    monkeypatch.setattr(dates, "now", lambda: datetime(2026, 11, 17, 12, 0, tzinfo=config.ZONE))
    monkeypatch.setattr(vdir.subprocess, "Popen", lambda command, **_: synced.append(command))
    synced.clear()
    server.asked.clear()
    return tmp_path


def run(coroutine):
    return asyncio.run(coroutine)


def only(folder, uid=None):
    """The one component of the file in `folder` that the tools wrote, or of `uid`.ics."""
    files = [f for f in folder.glob("*.ics") if uid and f.stem == uid or not uid and len(f.stem) == 36]
    assert len(files) == 1, files
    return next(c for c in icalendar.Calendar.from_ical(files[0].read_bytes()).walk() if c.name in ("VEVENT", "VTODO"))
