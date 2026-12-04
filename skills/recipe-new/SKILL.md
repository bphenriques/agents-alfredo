---
name: recipe-new
description: Add a recipe the user describes to the recipe library, asking for what is missing.
version: 3.0.1
metadata:
  hermes:
    category: productivity
---

# New recipe

## When to Use

The user describes a recipe of their own, or wants a dish that is not in the library yet, e.g. "cria uma receita",
"quarta temos convidados, faz um folhado de pato". For a link or a video, use `recipe-import` instead.

## Procedure

Code makes the draft from the user's words and the user resolves its checks.
A tool error is for you, not the user: do what it says, and ask the user only when it tells you to.

1. Ask in one message for whatever is missing: the name, the category (one of those `draft_recipe_from_text`
   takes), servings, total time in minutes, difficulty, each ingredient with its quantity, and the steps.
   Never guess a quantity.
2. `find_recipes` to check it is not in the library already.
3. `draft_recipe_from_text` with the name, the category, and the recipe in the user's words as `text`, adding nothing:
   ```
   <servings> porções, <time> minutos, <difficulty>.
   Ingredientes: <each with its quantity>.
   Passos: <the steps>.
   ```
4. Relay its reply exactly as returned.
5. When the user approves, `promote_draft` with the name, and relay its reply. If it names ingredients missing from
   `config/aisle.conf`, offer the `recipe-aisle` skill.
6. If it is for a day of the meal plan, `adjust_week` with that day and the recipe's name.
