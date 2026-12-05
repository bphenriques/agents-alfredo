"""The household budget: an MCP server over the markdown tables in the vault, through the fin CLI, which parses, sums,
validates and edits them."""
import argparse
import asyncio
import html
import json
import subprocess
from datetime import datetime, timedelta

from language import plain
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


def said(*texts):
    """The model's arguments as the user said them: it sometimes sends `>` as `&gt;`."""
    return [html.unescape(t).strip() for t in texts]


def eur(n):
    return f"{round(n, 2) + 0:,.2f} €".replace(",", " ").replace(".", ",")   # + 0 turns -0.0 into 0.0


def name(row):
    """A row as the user knows it: its category, and its description when that says more."""
    extra = row["description"] and plain(row["description"]) not in plain(row["category"])
    return f"{row['category']} ({row['description']})" if extra else row["category"]


def cost(row):
    return f"{eur(row['amount'])}/{PER[row['frequency']]}"


def per(row):
    return f"{eur(row['amount'])} por {PER[row['frequency']]}"


def describe(row):
    """A row with its cost, its share when split, and what it comes to a month when that differs."""
    shared = row["split"] is not None
    extra = [f"partilhada {row['split']:.0%}" if shared else "",
             f"≈ {eur(row['monthly'])}/mês" if row["frequency"] != "monthly" or shared else ""]
    return " · ".join([f"{name(row)}: {cost(row)}", *filter(None, extra)])


def fits(words, label):
    """Whether each of the user's words starts a word of `label`: plain substrings would find "renda" in "Prendas"."""
    names = plain(label).replace(">", " ").replace("(", " ").replace(")", " ").split()
    return all(any(n.startswith(w) for n in names) for w in plain(words).split())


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
    hits = exact or [i for i in items if fits(words, label(i))]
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
    if amount and difference:
        raise ToolError("Pass either `amount` (the new amount, negative for a refund) or `difference` (+5, -20), not both.")
    return [f"--amount={amount}"] if amount else [f"--by={difference}"] if difference else []


def category_line(group):
    subs = ", ".join(f"{i['name']} {eur(i['amount'])}" for i in group["items"] if i["name"])
    return f"- {group['name']}: {eur(group['amount'])}" + (f" ({subs})" if subs else "")


def unallocated(totals):
    return f"Por alocar: {eur(totals['unallocated'])}"


def moves(before, after):
    return f"Por alocar passa de {eur(before['unallocated'])} para {eur(after['unallocated'])}"


@tool
def budget_summary(period: str = "month") -> str:
    """The budget's totals: income, expenses (personal and shared), savings, what is left unallocated, and the
    transfer the user owes the joint account. `period` is "month" or "year"."""
    if period not in ("month", "year"):
        raise ToolError('period must be "month" or "year"')
    data = fin("summary")
    t = data[period]
    lines = [
        f"Orçamento por {'mês' if period == 'month' else 'ano'}:",
        f"- Rendimento: {eur(t['income'])}",
        f"- Despesas: {eur(t['expense'])} (pessoais {eur(t['personal'])}, partilhadas {eur(t['shared'])})",
        f"- Poupança: {eur(t['savings'])}",
        f"- **Por alocar: {eur(t['unallocated'])}**",
        f"- Transferência para a conta conjunta: {eur(t['sharedTransfer'])}",
    ]
    if data["problems"]:
        lines.append(f"{len(data['problems'])} linha(s) com problemas ficam de fora: corrige no Obsidian.")
    return "\n".join(lines)


@tool
def budget_entries(query: str = "") -> str:
    """Budget rows matching the user's words (a category, a description), with amount, frequency and split. Empty
    lists the categories with their monthly totals, and the sections (note headings) rows go under."""
    [query] = said(query)
    if not query:
        kinds = fin("categories")
        lines = []
        for kind, title in (("expense", "Despesas"), ("savings", "Poupança"), ("income", "Rendimento")):
            if kinds[kind]:
                lines += [f"{title} por mês:", *map(category_line, kinds[kind])]
        return "\n".join([*lines, f"Secções: {', '.join(s['heading'] for s in fin('sections'))}."])
    hits = [r for r in fin("entries") if fits(query, f"{r['category']} {r['description']}")]
    return "\n".join(map(describe, hits)) or f"Nada no orçamento com '{query}'."


@tool
def budget_what_if(row: str, amount: str = "", difference: str = "") -> str:
    """What the totals would be if one row changed, nothing saved. `row` is the user's words for it. Pass `amount`
    (the new amount) or `difference` ("+50", "-20")."""
    row, amount, difference = said(row, amount, difference)
    if not (amount or difference):
        raise ToolError("Pass `amount` or `difference`.")
    target = find(row)
    preview = fin("set", target["id"], f"--category={target['category']}", *change_of(amount, difference), "--dry-run")
    before, after = preview["before"], preview["after"]
    transfer = "" if before["sharedTransfer"] == after["sharedTransfer"] else (
        f", e a transferência conjunta de {eur(before['sharedTransfer'])} para {eur(after['sharedTransfer'])}")
    return (f"Se {name(target)} passar de {per(target)} para {per(preview['set'])}: "
            f"por alocar passa de {eur(before['unallocated'])} para {eur(after['unallocated'])}{transfer}. Nada foi gravado.")


@tool
def budget_update(row: str, amount: str = "", difference: str = "", category: str = "", description: str = "",
                  confirmed: bool = False) -> str:
    """Change one row: its amount, its category, its description, or several at once. `row` is the user's words for
    it. Pass `amount` (the new amount, negative for a refund) or `difference` ("+5", "-20"), and a new `category`
    ("Carro > Via Verde") or `description` to rename it. Returns a question first: when the user says yes call again
    with the same arguments and `confirmed` true."""
    row, amount, difference, category, description = said(row, amount, difference, category, description)
    if not (amount or difference or category or description):
        raise ToolError("Pass what changes: `amount`, `difference`, `category` or `description`.")
    target = find(row)
    renames = [f"--to-category={category}"] * bool(category) + [f"--to-description={description}"] * bool(description)
    preview = fin("set", target["id"], f"--category={target['category']}", *change_of(amount, difference), *renames, "--dry-run")
    new, priced = preview["set"], bool(amount or difference)
    # Keyed on what the user saw, so a relative change is never applied twice or to a row edited meanwhile.
    seen = ("update", target["id"], target["amount"], target["category"], target["description"],
            new["amount"], new["category"], new["description"])
    if not confirm(seen, confirmed):
        renamed = f" para {name(new)}" if name(new) != name(target) else ""
        price = f"{',' if renamed else ''} de {eur(target['amount'])} para {per(new)}" if priced else ""
        effect = f" {moves(preview['before'], preview['after'])}." if priced else ""
        return f"Altero {name(target)}{renamed}{price}?{effect}"
    final = [f"--amount={new['amount']}"] * priced + [f"--to-category={new['category']}"] * bool(category)
    final += [f"--to-description={new['description']}"] * bool(description)
    done = fin("set", target["id"], f"--category={target['category']}", *final, f"--was={target['amount']}")
    return f"Alterado: {name(done['set'])}, {per(done['set'])}." + (f" {unallocated(done['after'])}." if priced else "")


@tool
def budget_add(section: str, category: str, amount: str, description: str = "", frequency: str = "", split: str = "",
               kind: str = "", confirmed: bool = False) -> str:
    """Add a row under `section`: a note heading such as "💳 Despesas Fixas" (budget_entries with no words lists them),
    never a category. `category` may have a parent: "Carro > Via Verde". Leave `frequency` (monthly, quarterly or
    yearly), `split` (the user's share of a shared cost, 0 to 1; empty for a personal row) and `kind` (expense,
    savings or income) empty to take the table's defaults. Returns a question first: when the user says yes call again
    with the same arguments and `confirmed` true."""
    section, category, amount, description, frequency, split, kind = said(section, category, amount, description, frequency, split, kind)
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
        return (f"Adiciono {name(preview['added'])}, {per(preview['added'])}, em {place['heading']}? "
                f"{moves(preview['before'], preview['after'])}.")
    done = fin("add", *args)
    return f"Adicionado: {name(done['added'])}, {per(done['added'])}. {unallocated(done['after'])}."


@tool
def budget_remove(row: str, confirmed: bool = False) -> str:
    """Remove one row. `row` is the user's words for it. Returns a question first: when the user says yes call again
    with the same arguments and `confirmed` true."""
    [row] = said(row)
    target = find(row)
    preview = fin("remove", target["id"], f"--category={target['category']}", "--dry-run")
    if not confirm(("remove", target["id"], target["amount"]), confirmed):
        return f"Removo {name(target)} ({per(target)})? {moves(preview['before'], preview['after'])}."
    done = fin("remove", target["id"], f"--category={target['category']}", f"--was={target['amount']}")
    return f"Removido: {name(done['removed'])}. {unallocated(done['after'])}."


@tool
def budget_rename_category(category: str, new_name: str, confirmed: bool = False) -> str:
    """Rename a category and everything under it, in every budget note: "Carro" to "Automóvel" also renames
    "Carro > Seguro". Naming a category that exists merges the two. Returns a question first: when the user says yes
    call again with the same arguments and `confirmed` true."""
    category, new_name = said(category, new_name)
    if not new_name:
        raise ToolError("Pass `new_name`.")
    parts = [r["category"].split(" > ") for r in fin("entries")]
    names = list(dict.fromkeys(" > ".join(p[:k]) for p in parts for k in range(1, len(p) + 1)))
    found = pick(category, names, lambda n: n, lambda n: n)
    if not found:
        raise Refused(f"Não encontro a categoria '{category}'.")
    preview = fin("rename-category", f"--from={found}", f"--to={new_name}", "--dry-run")
    rows = preview["renamed"]
    # Keyed on the rows the user saw, so a category that gained or lost rows meanwhile is asked about again.
    if not confirm(("rename", found, new_name, tuple(r["id"] for r in rows)), confirmed):
        merge = f" {new_name} já existe: as linhas juntam-se." if preview["merged"] else ""
        return (f"Renomeio a categoria {found} para {new_name}? Muda {len(rows)} linha(s) em {len(preview['notes'])} "
                f"nota(s): {', '.join(dict.fromkeys(r['from'] for r in rows))}.{merge}")
    fin("rename-category", f"--from={found}", f"--to={new_name}", f"--count={len(rows)}")
    return f"Renomeado: {found} → {new_name}, {len(rows)} linha(s)."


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
