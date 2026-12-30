---
name: recipes
description: Find recipes in the library, put dishes in Cookidoo's My week and their groceries, or loose items, on the shopping list.
version: 6.1.0
metadata:
  hermes:
    category: productivity
---

# Recipes

## When to Use

The user looks for a recipe or an idea of what to cook, wants to cook a dish on a day, or wants a dish's groceries on
the shopping list.

## Procedure

Every `recipes` tool returns text for the user. Reply with it exactly as returned, links included, then at most one
short question. Never suggest a recipe the tools did not return.
A tool error is for you, not the user: do what it says, and ask the user only when it tells you to.

| The user says | Call |
|---|---|
| a food, a name or a description: "salmão", "algo com grão", "uma sopa rápida" | `find_recipes` with their words. A time, a difficulty or "sem carne"/"sem peixe" go in its arguments, a kind of dish ("sobremesa", "acompanhamento") in `folder` |
| how to make one | `read_recipe` with the path `find_recipes` gave |
| "faz X na quarta", "quinta fazemos X", "põe X nas compras" | `find_recipes` for each dish it does not have a path for yet, then one `add_dishes` with every dish, each with the day the user named |
| groceries that are not a dish: "põe leite e 2 limões nas compras" | one `add_groceries` with every item as they said it |
| a Cookidoo recipe is missing, "sincroniza o Cookidoo" | `sync_cookidoo` |

A recipe's page is the link `find_recipes` gives next to it, as is. Never build one.
A dish not in the library: the `recipe-new` skill, then `add_dishes` once it is promoted.
