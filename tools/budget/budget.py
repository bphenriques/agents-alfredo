"""The household budget: an MCP server over the markdown tables in the vault, through the fin CLI, which parses, sums,
validates and edits them."""

import argparse
import asyncio
import difflib
import html
import json
import re
import subprocess
import sys
from typing import Literal

from language import plain
from mcp.server.mcpserver.exceptions import ToolError
from server import Refused, confirm, server

FIN = "@fin@"
ROOT = "@budgetRoot@"
TIMEOUT = 30  # seconds: the vault is a network mount, and a hung one must not hold the server's lock forever
PER = {"monthly": "mês", "quarterly": "trimestre", "yearly": "ano"}
KINDS = {"expense": "despesas", "savings": "poupança", "income": "rendimento"}
UNREADABLE = "Não consigo ler o orçamento agora. Tenta daqui a pouco."
PROBLEMS = 3  # fin's exit code for a change that would add a problem

mcp, tool = server("budget")


def fin(command, *args):
    """fin's JSON answer. Agent words only ever reach it as `--option=value`, so they cannot become other options."""
    try:
        run = subprocess.run(
            [FIN, command, *args, "--json", f"--dir={ROOT}"], capture_output=True, text=True, timeout=TIMEOUT
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"fin: {e}", file=sys.stderr)
        raise Refused(UNREADABLE) from None
    if run.returncode == PROBLEMS:
        reasons = [line.split(": ", 1)[-1] for line in run.stderr.strip().splitlines()[1:]]
        raise Refused(f"Não gravei: a nota ficaria com um problema ({'; '.join(reasons)}).")
    if run.returncode == 2:
        raise ToolError(run.stderr.strip())
    if run.returncode:
        print(f"fin: {run.stderr.strip()}", file=sys.stderr)
        raise Refused(UNREADABLE)
    return json.loads(run.stdout)


def said(*texts):
    """The model's arguments as the user said them: it sometimes sends `>` as `&gt;`."""
    return [html.unescape(t).strip() for t in texts]


def eur(n):
    return f"{round(n, 2) + 0:,.2f} €".replace(",", " ").replace(".", ",")  # + 0 turns -0.0 into 0.0


def name(row):
    """A row as the user knows it: its category, and its description when that says more."""
    extra = row["description"] and plain(row["description"]) not in plain(row["category"])
    return f"{row['category']} ({row['description']})" if extra else row["category"]


def per(row):
    return f"{eur(row['amount'])} por {PER[row['frequency']]}"


def note_of(row):
    return row["id"].rsplit(":", 1)[0]


def describe(row):
    """A row with its cost, its share when split, and what it comes to a month when that differs."""
    shared = row["split"] is not None
    extra = [
        f"partilhada {row['split']:.0%}" if shared else "",
        f"≈ {eur(row['monthly'])} por mês" if row["frequency"] != "monthly" or shared else "",
    ]
    return " · ".join([f"{name(row)}: {per(row)}", *filter(None, extra)])


def words_of(text):
    return re.findall(r"\w+", plain(text))


def fits(words, label):
    """Whether each of the user's words starts a word of `label`: plain substrings would find "renda" in "Prendas"."""
    names = words_of(label)
    return all(any(n.startswith(w) for n in names) for w in words_of(words))


def pick(words, items, label, where=lambda i: i):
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
    found = pick(row, fin("entries"), name, lambda r: f"{note_of(r)}, {per(r)}")
    if not found:
        raise Refused(f"Não encontro '{row}' no orçamento.")
    return found


def categories(rows):
    """Every category in use, parents included, in order: "Carro" and "Carro > Seguro"."""
    parts = [r["category"].split(" > ") for r in rows]
    return list(dict.fromkeys(" > ".join(p[:k]) for p in parts for k in range(1, len(p) + 1)))


def change_of(amount, difference):
    if amount and difference:
        raise ToolError(
            "Pass either `amount` (the new amount, negative for a refund) or `difference` (+5, -20), not both."
        )
    if amount:
        return [f"--amount={amount}"]
    if difference:
        return [f"--by={difference}"]
    return []


def section_names(found):
    return [
        f"{s['section']} ({s['note']})" if [o["section"] for o in found].count(s["section"]) > 1 else s["section"]
        for s in found
    ]


def unallocated(totals):
    return f"Por alocar: {eur(totals['unallocated'])}"


def moves(before, after, lead="Por alocar"):
    return f"{lead} passa de {eur(before['unallocated'])} para {eur(after['unallocated'])}"


@tool
def budget_summary(period: Literal["month", "year"] = "month") -> str:
    """The budget's totals: income, expenses (personal and shared), savings, what is left unallocated, the transfer the
    user owes the joint account, and what non-monthly bills come to."""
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
    if t["setAside"]:
        lines.append(f"- Pôr de parte para despesas não mensais: {eur(t['setAside'])}")
    if data["problems"]:
        lines.append(f"{len(data['problems'])} linha(s) com problemas ficam de fora: corrige no Obsidian.")
    if data["variants"]:
        lines.append(f"Categorias escritas de mais de uma forma: {'; '.join(' / '.join(g) for g in data['variants'])}.")
    return "\n".join(lines)


@tool
def budget_entries(query: str = "") -> str:
    """Budget rows matching the user's words (a category, a description), with amount, frequency and split. Empty
    lists the categories and the sections (note headings) with their monthly totals."""
    [query] = said(query)
    if not query:
        kinds = fin("categories")
        lines = []
        for kind, title in (("expense", "Despesas"), ("savings", "Poupança"), ("income", "Rendimento")):
            if kinds[kind]:
                lines += [f"{title} por mês:", *(f"- {g['name']}: {eur(g['amount'])}" for g in kinds[kind])]
        found = fin("sections")
        totals = ", ".join(f"{n} {eur(s['amount'])}" for n, s in zip(section_names(found), found))
        return "\n".join([*lines, f"Secções por mês: {totals}."])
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
    transfer = (
        ""
        if before["sharedTransfer"] == after["sharedTransfer"]
        else (f", e a transferência conjunta de {eur(before['sharedTransfer'])} para {eur(after['sharedTransfer'])}")
    )
    return (
        f"Se {name(target)} passar de {per(target)} para {per(preview['set'])}: "
        f"{moves(before, after, 'por alocar')}{transfer}. Nada foi gravado."
    )


@tool
def budget_update(
    row: str, amount: str = "", difference: str = "", category: str = "", description: str = "", confirmed: bool = False
) -> str:
    """Change one row: its amount, its category, its description, or several at once. `row` is the user's words for
    it. Pass `amount` (the new amount, negative for a refund) or `difference` ("+5", "-20"), and a new `category`
    ("Carro > Via Verde") or `description` to rename it. Asks first: repeat with `confirmed` true once the user
    agrees."""
    row, amount, difference, category, description = said(row, amount, difference, category, description)
    if not (amount or difference or category or description):
        raise ToolError("Pass what changes: `amount`, `difference`, `category` or `description`.")
    target = find(row)
    renames = [f"--to-category={category}"] * bool(category) + [f"--to-description={description}"] * bool(description)
    preview = fin(
        "set", target["id"], f"--category={target['category']}", *change_of(amount, difference), *renames, "--dry-run"
    )
    new = preview["set"]
    if (new["amount"], new["category"], new["description"]) == (
        target["amount"],
        target["category"],
        target["description"],
    ):
        raise Refused(f"{name(target)} já está assim.")
    priced = new["amount"] != target["amount"]
    # Keyed on what the user saw, so a relative change is never applied twice or to a row edited meanwhile.
    seen = (
        "update",
        target["id"],
        target["amount"],
        target["category"],
        target["description"],
        new["amount"],
        new["category"],
        new["description"],
    )
    if not confirm(seen, confirmed):
        renamed = f" para {name(new)}" if name(new) != name(target) else ""
        price = ""
        if priced:
            comma = "," if renamed else ""
            price = f"{comma} de {eur(target['amount'])} para {per(new)}"
        effect = f" {moves(preview['before'], preview['after'])}." if priced else ""
        return f"Altero {name(target)}{renamed}{price}?{effect}"
    final = [f"--amount={new['amount']}"] * priced + [f"--to-category={new['category']}"] * bool(category)
    final += [f"--to-description={new['description']}"] * bool(description)
    done = fin("set", target["id"], f"--category={target['category']}", *final)
    return f"Alterado: {name(done['set'])}, {per(done['set'])}." + (f" {unallocated(done['after'])}." if priced else "")


@tool
def budget_add(
    category: str,
    amount: str,
    section: str = "",
    description: str = "",
    frequency: Literal["", "monthly", "quarterly", "yearly"] = "",
    split: str = "",
    kind: Literal["", "expense", "savings", "income"] = "",
    confirmed: bool = False,
) -> str:
    """Add a recurring row. `category` may have a parent: "Carro > Via Verde". `section` is a note heading such as
    "💳 Despesas Fixas", never a category; leave it empty unless the user named one. Leave `frequency`, `split` (the
    user's share of a shared cost, 0 to 1) and `kind` empty to take the table's defaults. Asks first: repeat with
    `confirmed` true once the user agrees."""
    category, amount, section, description, frequency, split, kind = said(
        category, amount, section, description, frequency, split, kind
    )
    rows, found = fin("entries"), fin("sections")
    known = categories(rows)
    # An existing name spelled differently is that category, never a second one.
    category = next((k for k in known if words_of(k) == words_of(category)), category)
    if section:
        place = pick(section, found, lambda s: s["section"], lambda s: s["note"])
        if not place:
            raise Refused(f"Não encontro a secção '{section}'. Há: {', '.join(section_names(found))}.")
    else:
        # The sections holding this category or, for a new sub-category, its parent.
        parent = category.split(" > ")[0]
        homes = {(note_of(r), r["section"]) for r in rows if r["category"] == category} or {
            (note_of(r), r["section"]) for r in rows if r["category"].split(" > ")[0] == parent
        }
        if len(homes) != 1:
            raise Refused(f"Em que secção fica {category}? Há: {', '.join(section_names(found))}.")
        [(note, section)] = homes
        place = {"note": note, "section": section}
    args = [place["note"], f"--section={place['section']}", f"--category={category}", f"--amount={amount}"]
    for option, value in (("description", description), ("frequency", frequency), ("split", split), ("type", kind)):
        if value:
            args.append(f"--{option}={value}")
    preview = fin("add", *args, "--dry-run")
    added = preview["added"]
    # Keyed on the row the user saw, not on how the model happened to write the amount.
    if not confirm(
        (
            "add",
            place["note"],
            place["section"],
            *(added[k] for k in ("category", "description", "amount", "frequency", "split", "kind")),
        ),
        confirmed,
    ):
        novelty = ""
        if category not in known:
            similar = difflib.get_close_matches(plain(category), [plain(k) for k in known], n=3, cutoff=0.75)
            names = [k for k in known if plain(k) in similar]
            novelty = f" Categoria nova: {category}." + (f" Parecidas: {', '.join(names)}." if names else "")
        effect = moves(preview["before"], preview["after"])
        return f"Adiciono {name(added)}, {per(added)}, em {place['section']}?{novelty} {effect}."
    done = fin("add", *args)
    return f"Adicionado: {name(done['added'])}, {per(done['added'])}. {unallocated(done['after'])}."


@tool
def budget_remove(row: str, confirmed: bool = False) -> str:
    """Remove one row. `row` is the user's words for it. Asks first: repeat with `confirmed` true once the user
    agrees."""
    [row] = said(row)
    target = find(row)
    if not confirm(("remove", target["id"], target["category"], target["amount"]), confirmed):
        preview = fin("remove", target["id"], f"--category={target['category']}", "--dry-run")
        return f"Removo {name(target)} ({per(target)})? {moves(preview['before'], preview['after'])}."
    done = fin("remove", target["id"], f"--category={target['category']}")
    return f"Removido: {name(done['removed'])}. {unallocated(done['after'])}."


@tool
def budget_rename_category(category: str, new_name: str, confirmed: bool = False) -> str:
    """Rename a category and everything under it, in every budget note: "Carro" to "Automóvel" also renames
    "Carro > Seguro". Naming a category that exists merges the two. Asks first: repeat with `confirmed` true once the
    user agrees."""
    category, new_name = said(category, new_name)
    if not new_name:
        raise ToolError("Pass `new_name`.")
    found = pick(category, categories(fin("entries")), lambda n: n)
    if not found:
        raise Refused(f"Não encontro a categoria '{category}'.")
    if found == new_name:
        raise Refused(f"A categoria já se chama {found}.")
    preview = fin("rename-category", f"--from={found}", f"--to={new_name}", "--dry-run")
    rows = preview["renamed"]
    # Keyed on the rows the user saw, so a category that gained or lost rows meanwhile is asked about again.
    if not confirm(("rename", found, new_name, tuple(r["id"] for r in rows)), confirmed):
        merge = f" {new_name} já existe: as linhas juntam-se." if preview["merged"] else ""
        spans = f" Abrange {' e '.join(KINDS[k] for k in preview['kinds'])}." if len(preview["kinds"]) > 1 else ""
        return (
            f"Renomeio a categoria {found} para {new_name}? Muda {len(rows)} linha(s) em {len(preview['notes'])} "
            f"nota(s): {', '.join(dict.fromkeys(r['from'] for r in rows))}.{merge}{spans}"
        )
    fin("rename-category", f"--from={found}", f"--to={new_name}")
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
