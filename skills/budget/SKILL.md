---
name: budget
description: Read and change the household budget kept in the vault's budget notes.
version: 1.6.0
metadata:
  hermes:
    category: productivity
---

# Budget

## When to Use

The user asks about their budget ("orçamento"): totals, what is left unallocated ("por alocar"), how much they owe
the joint account ("conta conjunta"), what a row or a category costs, what changing one would do, to change, add or
remove a row, or to rename or merge categories.

Not for one-off payments or records (a loan repayment, what someone paid on a date): budget rows are recurring
estimates, so those go in the note the user names, with the `vault` tool.

## Procedure

Every `budget` tool returns text for the user. Reply with it exactly as returned, then at most one short question.
A tool error is for you, not the user: do what it says, and ask the user only when it tells you to.

Pass rows, categories and sections as the user said them ("vodafone", "prenda de Natal", "despesas fixas"). Never
add up amounts, convert frequencies or work out totals yourself.

The tools that change the budget first return a question. Relay it, and call again with `confirmed` true only after
the user says yes ("sim", "confirmo").

| The user says | Call |
|---|---|
| how is the budget, how much is left, what goes to the joint account | `budget_summary`, `period` "year" when they say year |
| what categories are there, how much goes to each, what sections | `budget_entries` with no words |
| how much is a row, what is in a category: "e a Casa?" | `budget_entries` with their words |
| what if a row changed, can I afford something | `budget_what_if` with the row and `amount` or `difference` |
| a row now costs something else | `budget_update` with `amount` or `difference` |
| rename a row, change its category or description: "muda Tools para Carro > Via Verde" | `budget_update` with `category` or `description` |
| rename a whole category or merge two: "renomeia Carro para Automóvel", "junta X com Y" | `budget_rename_category` |
| a new recurring cost or saving | `budget_add` |
| a row is gone, cancelled | `budget_remove` |
