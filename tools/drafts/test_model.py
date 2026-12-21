import pytest
from mcp.server.mcpserver.exceptions import ToolError

from drafts import model

from .conftest import Page


@pytest.mark.parametrize(
    "reply", [b'{"choices": []}', b'{"choices": [{"message": {"content": "not json"}}]}', b"<html>"]
)
def test_a_malformed_model_reply_is_one_clear_error(reply, monkeypatch):
    monkeypatch.setattr(model.urllib.request, "urlopen", lambda req, timeout: Page(reply))
    with pytest.raises(ToolError, match="^The drafting model gave no usable answer"):
        model.ask_model("prompt", {})
