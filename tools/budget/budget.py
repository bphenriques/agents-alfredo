"""The household budget: an MCP server over the markdown tables in the vault, through the fin CLI, which parses, sums,
validates and edits them."""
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
TIMEOUT = 30   # seconds; the vault is a network mount, and a hung one must not hold the server's lock forever
PER = {"monthly": "mês", "quarterly": "trimestre", "yearly": "ano"}
UNREADABLE = "Não consigo ler o orçamento agora. Tenta daqui a pouco."

mcp, tool = server("budget")
asked = {}   # each change awaiting confirmation, and when it was asked


def fin(command, *args):
    """fin's JSON answer. Agent words only ever reach it as `--option=value`, so they cannot become other options."""
    try:
        run = subprocess.run([FIN, command, *args, "--json", f"--dir={ROOT}"], capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        raise Refused(UNREADABLE) from None
    if run.returncode == 2:
        message = run.stderr.strip()
        if "would add problems" in message:
            raise Refused("Não gravei: a alteração deixaria a tabela com problemas. Vê a nota no Obsidian.")
        if "changed since it was read" in message:
            raise Refused("Essa linha mudou entretanto. Pergunta-me outra vez.")
        raise ToolError(message)
    if run.returncode:
        raise Refused(UNREADABLE)
    return json.loads(run.stdout)


def eur(n):
    return f"{round(n, 2) + 0:,.2f} €".replace(",", " ").replace(".", ",")   # + 0 turns -0.0 into 0.0


def name(row):
    """A row as the user knows it: its category, and its description when that says more."""
    extra = row["description"] and plain(row["description"]) not in plain(row["category"])
    return f"{row['category']} ({row['description']})" if extra else row["category"]


def cost(row):
    return f"{eur(row['amount'])}/{PER[row['frequency']]}"


def describe(row):
    """A row with its cost, its share when split, and what it comes to a month when that differs."""
    shared = row["split"] is not None
    extra = [f"partilhada {row['split']:.0%}" if shared else "",
             f"≈ {eur(row['monthly'])}/mês" if row["frequency"] != "monthly" or shared else ""]
    return " · ".join([f"{name(row)}: {cost(row)}", *filter(None, extra)])


def confirm(change, confirmed):
    """Whether to apply `change`: only once the user was asked exactly this, a moment ago."""
    at = datetime.now()
    if confirmed and at - asked.get(change, datetime.min) <= CONFIRM_FOR:
        del asked[change]
        return True
    asked[change] = at
    return False


def pick(words, items, label, where):
    """The one item the user's words name: an exact name wins over partial matches. Several left is a question back,
    with `where` beside names that repeat."""
    if not words.strip():
        raise ToolError("Pass the user's words for it.")
    exact = [i for i in items if plain(label(i)) == plain(words)]
    hits = exact or [i for i in items if matches(words, label(i))]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        return None
    names = [label(i) for i in hits]
    options = [f"{n} ({where(i)})" if names.count(n) > 1 else n for n, i in zip(names, hits)]
    raise Refused(f"'{words}' pode ser: {', '.join(options)}. Qual?")


def find(row):
    rows = fin("entries")
    found = pick(row, rows, name, lambda r: r["id"].rsplit(":", 1)[0])
    if not found:
        raise Refused(f"Não encontro '{row}' no orçamento.")
    return found


def change_of(amount, difference):
    if bool(amount) == bool(difference):
        raise ToolError("Pass either `amount` (the new amount, negative for a refund) or `difference` (+5, -20).")
    return f"--amount={amount}" if amount else f"--by={difference}"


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
    lists the categories."""
    rows = fin("entries")
    if not query.strip():
        return "Categorias: " + ", ".join(dict.fromkeys(r["category"].split(" > ")[0] for r in rows)) + "."
    hits = [r for r in rows if matches(query, f"{r['category']} {r['description']}")]
    return "\n".join(map(describe, hits)) or f"Nada no orçamento com '{query}'."


@tool
def budget_what_if(row: str, amount: str = "", difference: str = "") -> str:
    """What the totals would be if one row changed, nothing saved. `row` is the user's words for it. Pass `amount`
    (the new amount) or `difference` ("+50", "-20")."""
    target = find(row)
    preview = fin("set", target["id"], f"--category={target['category']}", change_of(amount, difference), "--dry-run")
    before, after = preview["before"], preview["after"]
    return (f"Se {name(target)} passar de {cost(target)} para {cost(preview['set'])}: "
            f"por alocar {eur(before['unallocated'])} → {eur(after['unallocated'])}/mês, "
            f"transferência conjunta {eur(before['sharedTransfer'])} → {eur(after['sharedTransfer'])}/mês. Nada foi gravado.")


@tool
def budget_update(row: str, amount: str = "", difference: str = "", confirmed: bool = False) -> str:
    """Change one row's amount. `row` is the user's words for it. Pass `amount` (the new amount, negative for a refund)
    or `difference` ("+5", "-20"). Returns a question first: when the user says yes call again with the same arguments
    and `confirmed` true."""
    target = find(row)
    preview = fin("set", target["id"], f"--category={target['category']}", change_of(amount, difference), "--dry-run")
    new = preview["set"]["amount"]
    # Keyed on the amounts the user saw, so a relative change is never applied twice or to a row edited meanwhile.
    if not confirm(("update", target["id"], target["amount"], new), confirmed):
        return f"Altero {name(target)} de {cost(target)} para {cost(preview['set'])}? {unallocated(preview['after'])} depois."
    done = fin("set", target["id"], f"--category={target['category']}", f"--amount={new}", f"--was={target['amount']}")
    return f"Alterado: {name(done['set'])}, {cost(done['set'])}. {unallocated(done['after'])}."


@tool
def budget_add(section: str, category: str, amount: str, description: str = "", frequency: str = "", split: str = "",
               kind: str = "", confirmed: bool = False) -> str:
    """Add a row to the budget table under `section` (a heading's words). Leave `frequency` (monthly, quarterly or
    yearly), `split` (the user's share, 0 to 1) and `kind` (expense, savings or income) empty to take the table's
    defaults. Returns a question first: when the user says yes call again with the same arguments and `confirmed` true."""
    found = fin("sections")
    place = pick(section, found, lambda s: s["heading"], lambda s: s["note"])
    if not place:
        raise Refused(f"Não encontro a secção '{section}'. Há: {', '.join(s['heading'] for s in found)}.")
    args = [place["note"], f"--under={place['heading']}", f"--category={category}", f"--amount={amount}"]
    for option, value in (("description", description), ("frequency", frequency), ("split", split), ("type", kind)):
        if value:
            args.append(f"--{option}={value}")
    preview = fin("add", *args, "--dry-run")
    if not confirm(("add", *args), confirmed):
        return f"Adiciono {name(preview['added'])}, {cost(preview['added'])}, em {place['heading']}? {unallocated(preview['after'])} depois."
    done = fin("add", *args)
    return f"Adicionado: {name(done['added'])}, {cost(done['added'])}. {unallocated(done['after'])}."


@tool
def budget_remove(row: str, confirmed: bool = False) -> str:
    """Remove one row. `row` is the user's words for it. Returns a question first: when the user says yes call again
    with the same arguments and `confirmed` true."""
    target = find(row)
    preview = fin("remove", target["id"], f"--category={target['category']}", "--dry-run")
    if not confirm(("remove", target["id"], target["amount"]), confirmed):
        return f"Removo {name(target)} ({cost(target)})? {unallocated(preview['after'])} depois."
    done = fin("remove", target["id"], f"--category={target['category']}", f"--was={target['amount']}")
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
