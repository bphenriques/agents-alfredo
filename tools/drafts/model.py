"""Asking the model for structured answers, and the rules it follows for ingredients."""

import json
import urllib.error
import urllib.request

from mcp.server.mcpserver.exceptions import ToolError
from drafts import config, deadline


INGREDIENT = {
    "type": "object",
    "required": ["name", "quantity", "unit", "note"],
    "properties": {
        "name": {"type": "string"},
        "quantity": {"type": "string"},
        "unit": {"type": "string"},
        "note": {"type": "string"},
    },
}
RULES = (
    """Rules for each ingredient, as the source writes it (code translates it later):
- name: the product as a shop sells it, singular, lowercase, without size, state or preparation.
- quantity: a number exactly as the source gives it ("100", "1/2"), or "" when it gives none. Never estimate one.
- unit: "g", "kg", "ml", "l", "dl", "c. sopa", "c. chá", "pitada", a count of parts in the plural ("dentes",
  "cloves", "folhas"), the source's own word otherwise ("tbsp", "cup"), or "" for a plain count.
- note: size, state or preparation ("large", "picada"), or "".
Examples:
- "2 plump garlic cloves, peeled" -> garlic, 2, cloves, "plump, peeled"
- "50g unsalted butter" -> butter, 50, g, "unsalted"
- "3 large eggs" -> egg, 3, "", "large"
- "3 c. de sopa azeite" -> azeite, 3, c. sopa, ""
- "100g de cebola picada" -> cebola, 100, g, "picada"
- "sal e pimenta q.b." -> two ingredients: sal, "", "", ""; pimenta, "", "", """
    ""
)


def ask_model(prompt, schema):
    body = {
        "model": config.MODEL,
        "stream": False,
        "reasoning_effort": "none",
        "temperature": 0,
        "response_format": {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}},
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        f"{config.MODEL_URL}/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=deadline.left()) as r:
        reply = r.read()
    try:
        return json.loads(json.loads(reply)["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise ToolError(f"The drafting model gave no usable answer: {reply[:200]!r}. Try again.") from None
