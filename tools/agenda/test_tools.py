import asyncio
import os
import sys
from datetime import date, datetime, timedelta

import icalendar
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

import server
from agenda import config, dates, tasks, tools

from .conftest import event, ics, only, run, synced, todo


def test_changes_refuse_the_past_and_words_that_are_no_day(calendars_dir):
    assert dates.resolve("10/11") == date(2026, 11, 10)  # reading the past is fine
    with pytest.raises(server.Refused, match="já passou"):
        dates.resolve("ontem", future=True)
    with pytest.raises(ToolError, match="is not a day"):
        run(tools.add_event("X", "breve"))


def test_a_missing_default_calendar_is_said(calendars_dir, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT", "gone")
    assert run(tools.add_event("X", "quinta")) == "Falta a pasta do calendário principal (gone): nada mudou."
    assert synced == []


def test_list_events_merges_calendars_and_tasks(calendars_dir):
    assert run(tools.list_events("quinta")) == (
        "qui 19/11\n- 07:00–08:00 Ginásio\n- 15:00–16:00 Dentista (Rua Augusta 120)\n"
        "- 20:00–22:00 Jantar com amigos · Casa 🏠 Partilhado"
    )
    assert run(tools.list_events("sexta")) == "sex 20/11\n- Pagar a luz (tarefa)"
    assert run(tools.list_events("8/12")) == "ter 08/12\n- Feriado (dia todo)"


def test_list_events_over_several_days(calendars_dir):
    assert run(tools.list_events("quinta", 2)).split("\n\n")[1] == "sex 20/11\n- Pagar a luz (tarefa)"
    assert run(tools.list_events("21/11", 2)) == "Nada de sáb 21/11 a dom 22/11."
    assert run(tools.list_events("21/11", 1)) == "Nada para sáb 21/11."


def test_add_event_timed_in_the_default_calendar(calendars_dir):
    assert run(tools.add_event("Cabeleireiro", "quinta", "9h30")) == "Adicionado: Cabeleireiro, qui 19/11 09:30–10:30."
    added = only(calendars_dir / "personal")
    assert added["DTSTART"].dt == datetime(2026, 11, 19, 9, 30, tzinfo=config.ZONE)
    assert "- 09:30–10:30 Cabeleireiro" in run(tools.list_events("quinta"))


def test_add_event_by_calendar_name_whole_day(calendars_dir):
    assert (
        run(tools.add_event("Férias", "29/11", calendar="partilhado"))
        == "Adicionado: Férias, dom 29/11 (dia todo) · Casa 🏠 Partilhado."
    )
    assert only(calendars_dir / "shared")["DTSTART"].dt == date(2026, 11, 29)


def test_add_event_refusals(calendars_dir):
    with pytest.raises(ToolError, match="calendars match"):
        run(tools.add_event("X", "quinta", calendar="trabalho"))
    assert run(tools.add_event("X", "ontem")) == "seg 16/11 já passou."
    with pytest.raises(ToolError, match="needs a time"):
        run(tools.add_event("X", "quinta", duration="1h"))


def test_edit_event_asks_first_and_keeps_the_length(calendars_dir):
    before = (calendars_dir / "personal" / "dentista.ics").read_text()
    question = run(tools.edit_event("dentista", "quinta", new_day="sexta", confirmed=True))  # never asked yet: asks
    assert question == "Mudo Dentista de qui 19/11 15:00–16:00 para sex 20/11 15:00–16:00?"
    assert (calendars_dir / "personal" / "dentista.ics").read_text() == before
    assert (
        run(tools.edit_event("dentista", "quinta", new_day="sexta", confirmed=True))
        == "Alterado: Dentista, sex 20/11 15:00–16:00."
    )
    changed = only(calendars_dir / "personal", "dentista")
    assert changed["DTEND"].dt - changed["DTSTART"].dt == timedelta(hours=1)
    assert changed["SEQUENCE"] == 1


def test_edit_event_confirms_only_what_was_asked(calendars_dir):
    run(tools.edit_event("dentista", "quinta", new_time="10h"))
    assert "?" in run(tools.edit_event("dentista", "quinta", new_time="11h", confirmed=True))


def test_remove_event(calendars_dir):
    assert (
        run(tools.remove_event("jantar", "quinta"))
        == "Removo Jantar com amigos, qui 19/11 20:00–22:00 · Casa 🏠 Partilhado?"
    )
    assert (
        run(tools.remove_event("jantar", "quinta", confirmed=True))
        == "Removido: Jantar com amigos, qui 19/11 20:00–22:00 · Casa 🏠 Partilhado."
    )
    assert not (calendars_dir / "shared" / "jantar.ics").exists()


def test_repeating_events_and_misses_are_refused(calendars_dir):
    assert run(tools.remove_event("ginasio", "quinta")) == "Recorrente: altera na app do calendário."
    with pytest.raises(ToolError, match="That day has: Dentista, Ginásio, Jantar com amigos"):
        run(tools.edit_event("reunião", "quinta", new_time="10h"))


def test_tasks_lifecycle(calendars_dir):
    assert (
        run(tools.list_tasks())
        == "- Rever o seguro (atrasada desde ter 10/11)\n- Pagar a luz (até sex 20/11)\n- Comprar pão"
    )
    assert run(tools.add_task("Renovar o cartão", "29/11")) == "Tarefa adicionada: Renovar o cartão (até dom 29/11)."
    assert run(tools.complete_task("luz")) == "Feito: Pagar a luz."
    assert only(calendars_dir / "personal", "luz")["STATUS"] == "COMPLETED"
    assert (
        run(tools.list_tasks())
        == "- Rever o seguro (atrasada desde ter 10/11)\n- Renovar o cartão (até dom 29/11)\n- Comprar pão"
    )
    assert run(tools.reopen_task("luz")) == "Reaberta: Pagar a luz (até sex 20/11)."
    assert "COMPLETED" not in only(calendars_dir / "personal", "luz")


def test_edit_and_remove_task_ask_first(calendars_dir):
    assert run(tools.edit_task("pão", new_due="sexta")) == "Mudo a data de Comprar pão para sex 20/11?"
    assert (
        run(tools.edit_task("pão", new_title="Comprar pão e leite"))
        == "Mudo a tarefa Comprar pão para Comprar pão e leite?"
    )
    assert (
        run(tools.edit_task("pão", new_due="sexta", confirmed=True)) == "Tarefa alterada: Comprar pão (até sex 20/11)."
    )
    assert run(tools.remove_task("mãe", confirmed=True)) == "Removo a tarefa Ligar à mãe?"
    assert run(tools.remove_task("mãe", confirmed=True)) == "Tarefa removida: Ligar à mãe."
    with pytest.raises(ToolError, match="No open task"):
        run(tools.complete_task("mãe"))


def test_a_reminder_is_a_task_due_then_with_an_alarm(calendars_dir):
    assert (
        run(tools.add_task("Ligar ao canalizador", time="18h"))
        == "Tarefa adicionada: Ligar ao canalizador (até ter 17/11 às 18:00)."
    )
    task = only(calendars_dir / "personal")
    assert task["DUE"].dt == datetime(2026, 11, 17, 18, 0, tzinfo=config.ZONE)
    [alarm] = task.walk("VALARM")
    assert alarm["ACTION"] == "DISPLAY"
    assert b"TRIGGER;VALUE=DATE-TIME:20261117T180000Z" in task.to_ical()
    assert run(tools.add_task("Tarde demais", time="9h")) == "ter 17/11 09:00 já passou."


def test_a_reminder_moves_with_its_task(calendars_dir):
    run(tools.add_task("Ligar ao canalizador", "sexta", "18h"))
    assert (
        run(tools.edit_task("canalizador", new_due="sábado"))
        == "Mudo a data de Ligar ao canalizador para sáb 21/11 às 18:00?"
    )
    run(tools.edit_task("canalizador", new_due="sábado", confirmed=True))
    [alarm] = only(calendars_dir / "personal").walk("VALARM")
    assert alarm["TRIGGER"].dt == datetime(2026, 11, 21, 18, 0, tzinfo=config.ZONE)
    run(tools.edit_task("pão", new_time="19h"))
    assert (
        run(tools.edit_task("pão", new_time="19h", confirmed=True))
        == "Tarefa alterada: Comprar pão (até ter 17/11 às 19:00)."
    )
    assert len(only(calendars_dir / "personal", "pao").walk("VALARM")) == 1


def test_every_change_syncs(calendars_dir):
    run(tools.list_tasks())
    assert synced == []
    run(tools.add_task("Renovar o cartão"))
    run(tools.complete_task("cartão"))
    run(tools.remove_task("cartão"))
    run(tools.remove_task("cartão", confirmed=True))
    assert synced == [["true"]] * 3


def test_the_server_starts_and_offers_its_tools():
    async def tools():
        server = StdioServerParameters(command=sys.executable, args=["-m", "agenda.tools", "serve"], env={**os.environ})
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return {t.name for t in (await session.list_tools()).tools}

    assert asyncio.run(tools()) == {
        "list_events",
        "add_event",
        "edit_event",
        "remove_event",
        "list_tasks",
        "add_task",
        "edit_task",
        "complete_task",
        "reopen_task",
        "remove_task",
    }


def test_today_and_this_week(calendars_dir):
    assert run(tools.list_events()) == "hoje, ter 17/11\n- Rever o seguro (tarefa, atrasada desde ter 10/11)"
    week = run(tools.list_events("esta semana")).split("\n\n")
    assert [d.split("\n")[0] for d in week] == ["hoje, ter 17/11", "qui 19/11", "sex 20/11"]


def test_files_are_parsed_again_only_when_they_change(calendars_dir, monkeypatch):
    run(tools.list_events("quinta"))
    calls = []
    monkeypatch.setattr(tasks.icalendar.Calendar, "from_ical", lambda data: calls.append(data) or icalendar.Calendar())
    run(tools.list_events("quinta"))
    assert calls == []
    (calendars_dir / "personal" / "pao.ics").write_text(ics(todo("pao", "Comprar pão e leite")))
    run(tools.list_tasks())
    assert len(calls) == 1


def test_an_event_stored_in_utc_is_on_its_local_day(calendars_dir):
    (calendars_dir / "shared" / "late.ics").write_text(
        ics(event("late", "Concerto", "DTSTART:20260710T233000Z", "DTEND:20260711T010000Z"))
    )
    assert run(tools.list_events("10/07")) == "Nada para sex 10/07."
    assert "Concerto" in run(tools.list_events("11/07"))
    assert run(tools.remove_event("concerto", "11/07")).startswith("Removo Concerto")


def test_ambiguous_tasks_are_named(calendars_dir):
    run(tools.add_task("Pagar a água", "29/11"))
    with pytest.raises(ToolError, match="2 tasks match 'pagar': Pagar a luz, Pagar a água|Pagar a água, Pagar a luz"):
        run(tools.complete_task("pagar"))
