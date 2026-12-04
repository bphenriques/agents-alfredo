---
name: budget
description: Read and change the household budget kept in the vault's budget notes.
version: 1.0.0
metadata:
  hermes:
    category: productivity
---

# Budget

## When to Use

The user asks about their budget ("orçamento"): totals, what is left unallocated ("por alocar"), how much they owe
the joint account ("conta conjunta"), what a row costs, what changing one would do, or to change, add or remove a row.

## Procedure

Every `budget` tool returns text for the user. Reply with it exactly as returned, then at most one short question.
A tool error is for you, not the user: do what it says, and ask the user only when it tells you to.

Pass rows and amounts as the user said them ("vodafone", "prenda de Natal", "45", "+10"). Never add up amounts,
convert frequencies or work out totals yourself.

`budget_update`, `budget_add` and `budget_remove` first return a question. Relay it. Only after the user says yes
("sim", "confirmo"), call the same tool again with the same arguments and `confirmed` true.

| The user says | Call |
|---|---|
| how is the budget, how much is left, totals for the month or the year | `budget_summary`, `period` "year" when they say year |
| how much do I owe or send to the joint account | `budget_summary` |
| how much is a row, what is in a category | `budget_entries` with their words |
| what if a row changed, can I afford something | `budget_what_if` with the row and the new amount or difference |
| a row now costs something else | `budget_update` |
| a new recurring cost or saving | `budget_add`: ask which note and section when they did not say |
| a row is gone, cancelled | `budget_remove` |
