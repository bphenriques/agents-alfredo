---
name: recipe-aisle
description: Complete the recipes' config/aisle.conf, the shopping list's sections and ingredient names, with the ingredients it lacks.
version: 2.0.0
metadata:
  hermes:
    category: productivity
---

# Complete aisle.conf

## When to Use

The user asks to complete or tidy `config/aisle.conf`, or a promoted recipe has ingredients it lacks.

## Procedure

1. `draft_aisle`. It takes minutes.
2. Relay its reply exactly as returned. The user reviews `drafts/aisle.conf`.
3. When the user approves, `promote_draft` with `aisle.conf`, and relay its reply.
