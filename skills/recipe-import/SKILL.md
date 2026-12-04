---
name: recipe-import
description: Import a recipe from a web page, YouTube, Instagram or TikTok link into the recipe library.
version: 4.0.1
metadata:
  hermes:
    category: productivity
---

# Import a recipe

## When to Use

The user sends a link to a recipe (a web page, or a YouTube, Instagram or TikTok video) to keep it.

## Procedure

Code makes the draft and the user resolves its checks.
A tool error is for you, not the user: do what it says, and ask the user only when it tells you to.

1. `draft_recipe_from_link` with the link. It takes minutes.
   - "No recipe here": relay it, and offer the `recipe-new` skill.
   - "A draft … exists already": relay it. The user reviews it, or deletes it to start over.
2. Relay its reply exactly as returned. You may show the photo. If a check says the caption links to a recipe page,
   offer to draft from that page instead.
3. When the user approves, `promote_draft` with the draft's name, and relay its reply. If it names ingredients
   missing from `config/aisle.conf`, offer the `recipe-aisle` skill.
