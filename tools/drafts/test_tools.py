import asyncio
import subprocess

import pytest

from drafts import config, model, tools
from server import Refused


def test_a_refusal_reaches_the_user_as_the_tools_reply(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DRAFTS", tmp_path)
    assert asyncio.run(tools.promote_draft("Nada")) == f"No draft Nada in a folder of {tmp_path}"


def test_only_a_web_address_is_drafted(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DRAFTS", tmp_path)
    assert asyncio.run(tools.draft_recipe_from_link("file:///etc/passwd")) == "file:///etc/passwd is not a web address."


def test_a_failed_download_or_program_is_one_line(monkeypatch):
    def gone(*_):
        raise model.urllib.error.HTTPError("https://example.test/r", 404, "Not Found", {}, None)

    def broken(*_):
        raise subprocess.CalledProcessError(1, ["/nix/store/x-yt-dlp/bin/yt-dlp"], stderr="ERROR: Private video\n")

    with pytest.raises(Refused, match="^https://example.test/r answered 404 Not Found: nothing changed.$"):
        tools.attempt(gone)
    with pytest.raises(Refused, match="^yt-dlp failed: ERROR: Private video. Nothing changed.$"):
        tools.attempt(broken)
