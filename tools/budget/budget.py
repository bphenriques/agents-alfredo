"""The household budget: an MCP server over the markdown tables in the vault, through the fin CLI, which parses, sums
and edits them."""
import argparse
import asyncio
import json
import subprocess
from datetime import datetime, timedelta

from language import matches, plain
from mcp.server.mcpserver.exceptions import ToolError
from server import Refused, server

FIN = "@fin@"
ROOT = "@budgetRoot@"   # the vault folder holding the budget notes
CONFIRM_FOR = timedelta(minutes=10)   # a "sim" must answer the question the user just read
PER = {"monthly": "mês", "quarterly": "trimestre", "yearly": "ano"}

mcp, tool = server("budget")
asked = {}   # each change awaiting confirmation, and when it was asked


def fin(*args):
    """fin's JSON answer. Its refusals (a guard, a change that would break a table) are instructions for the model."""
    run = subprocess.run([FIN, *args, "--dir", ROOT, "--json"], capture_output=True, text=True)
    if run.returncode == 2:
        raise ToolError(run.stderr.strip())
    if run.returncode:
        raise RuntimeError(run.stderr.strip())
    return json.loads(run.stdout)


def eur(n):
    return f"{n:,.2f} €".replace(",", " ").replace(".", ",")


def name(row):
    """A row as the user knows it: its category, and its description when that says more."""
    extra = row["description"] and plain(row["description"]) not in plain(row["category"])
    return f"{row['category']} ({row['description']})" if extra else row["category"]


def cost(row):
    return f"{eur(row['amount'])}/{PER[row['frequency']]}"


def confirm(change, confirmed):
    """Whether to apply `change`: only once the user was asked exactly this, a moment ago."""
    at = datetime.now()
    if confirmed and at - asked.get(change, datetime.min) <= CONFIRM_FOR:
        del asked[change]
        return True
    asked[change] = at
    return False


def find(row):
    """The one budget row the user means, or a question back when the words fit several."""
    hits = [r for r in fin("entries") if matches(row, f"{r['category']} {r['description']}")]
    if not hits:
        raise Refused(f"Não encontro '{row}' no orçamento.")
    if len(hits) > 1:
        raise Refused(f"'{row}' pode ser: {', '.join(name(r) for r in hits)}. Qual?")
    return hits[0]


def describe(row):
    """A row with its cost, its share when split, and what it comes to a month when that differs."""
    shared = row["split"] is not None
    extra = [f"partilhada {row['split']:.0%}" if shared else "",
             f"≈ {eur(row['monthly'])}/mês" if row["frequency"] != "monthly" or shared else ""]
    return " · ".join([f"{name(row)}: {cost(row)}", *filter(None, extra)])


def unallocated(totals):
    return f"Por alocar: {eur(totals['unallocated'])}/mês"


@tool
def budget_summary(period: str = "month") -> str:
    """The budget's totals: income, expenses (personal and shared), savings, what is left unallocated, and the
    transfer the user owes the joint account. `period` is "month" or "year"."""
    if period not in ("month", "year"):
        raise ToolError('period must be "month" or "year"')
    data = fin("summary")
    t, per = data[period], "mês" if period == "month" else "ano"
    lines = [
        f"Por {per}: rendimento {eur(t['income'])}, despesas {eur(t['expense'])} (pessoais {eur(t['personal'])}, "
        f"partilhadas {eur(t['shared'])}), poupança {eur(t['savings'])}, por alocar {eur(t['unallocated'])}.",
        f"Transferência para a conta conjunta: {eur(t['sharedTransfer'])}/{per}.",
    ]
    if data["problems"]:
        lines.append(f"{len(data['problems'])} linha(s) com problemas ficam de fora: corrige no Obsidian.")
    return "\n".join(lines)


@tool
def budget_entries(query: str = "") -> str:
    """Budget rows matching the user's words (a category, a description), with amount, frequency and split. Empty
    lists them all."""
    rows = [r for r in fin("entries") if matches(query, f"{r['category']} {r['description']}")]
    if not rows:
        return f"Nada no orçamento com '{query}'."
    return "\n".join(map(describe, rows))


@tool
def budget_what_if(row: str, change: str) -> str:
    """What the totals would be if one row changed, nothing saved. `row` is the user's words for it; `change` is a
    new amount ("45") or a difference ("+50", "-20")."""
    target = find(row)
    data = fin("summary", "--adjust", f"{target['id']}={change}")
    now, then = data["now"], data["next"]
    new = data["changes"][0]["amount"]
    return (f"Se {name(target)} passar de {cost(target)} para {eur(new)}/{PER[target['frequency']]}: "
            f"por alocar {eur(now['unallocated'])} → {eur(then['unallocated'])}/mês, "
            f"transferência conjunta {eur(now['sharedTransfer'])} → {eur(then['sharedTransfer'])}/mês. Nada foi gravado.")


@tool
def budget_update(row: str, new_amount: str, confirmed: bool = False) -> str:
    """Change one row's amount. `row` is the user's words for it; `new_amount` a new amount or a difference ("+5").
    Returns a question first: when the user says yes call again with the same arguments and `confirmed` true."""
    target = find(row)
    if not confirm(("update", target["id"], new_amount), confirmed):
        data = fin("summary", "--adjust", f"{target['id']}={new_amount}")
        new = data["changes"][0]["amount"]
        return (f"Altero {name(target)} de {cost(target)} para {eur(new)}/{PER[target['frequency']]}? "
                f"Por alocar fica {eur(data['next']['unallocated'])}/mês.")
    done = fin("set", target["id"], new_amount, "--category", target["category"])
    return f"Alterado: {name(done['set'])}, {cost(done['set'])}. {unallocated(done['after'])}."


@tool
def budget_add(note: str, section: str, category: str, amount: str, description: str = "", frequency: str = "",
               split: str = "", kind: str = "", confirmed: bool = False) -> str:
    """Add a row to the table under `section` (a heading's words) in `note` (a file in the budget folder, such as
    personal.md). Leave `frequency`, `split` and `kind` (expense, savings or income) empty to take the table's
    defaults. Returns a question first: when the user says yes call again with the same arguments and `confirmed` true."""
    args = [note, "--under", section, "--category", category, "--amount", amount]
    for flag, value in (("--description", description), ("--frequency", frequency), ("--split", split), ("--type", kind)):
        if value:
            args += [flag, value]
    if not confirm(("add", *args), confirmed):
        return f"Adiciono {category}{f' ({description})' if description else ''}, {amount}, em {note} › {section}?"
    done = fin("add", *args)
    return f"Adicionado: {name(done['added'])}, {cost(done['added'])}. {unallocated(done['after'])}."


@tool
def budget_remove(row: str, confirmed: bool = False) -> str:
    """Remove one row. `row` is the user's words for it. Returns a question first: when the user says yes call again
    with the same arguments and `confirmed` true."""
    target = find(row)
    if not confirm(("remove", target["id"]), confirmed):
        data = fin("summary", "--adjust", f"{target['id']}=0")
        return f"Removo {name(target)} ({cost(target)})? Por alocar fica {eur(data['next']['unallocated'])}/mês."
    done = fin("remove", target["id"], "--category", target["category"])
    return f"Removido: {name(done['removed'])}. {unallocated(done['after'])}."


def main():
    p = argparse.ArgumentParser(prog="budget", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="the MCP server, over stdio")
    sub.add_parser("summary", help="print this month's totals")
    match p.parse_args().command:
        case "serve":
            mcp.run()
        case "summary":
            print(asyncio.run(budget_summary()))


if __name__ == "__main__":
    main()
