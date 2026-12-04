import asyncio

from server import Refused, server

mcp, tool = server("test")


@tool
def plain(word: str) -> str:
    """A plain function."""
    if word == "no":
        raise Refused("Não.")
    return word.upper()


@tool
async def awaited(word: str) -> str:
    """A coroutine."""
    raise Refused(f"Não: {word}.")


def test_a_refusal_is_the_reply_from_a_function_or_a_coroutine():
    assert asyncio.run(plain("sim")) == "SIM"
    assert asyncio.run(plain("no")) == "Não."
    assert asyncio.run(awaited("já")) == "Não: já."


def test_the_tools_keep_their_names_docs_and_arguments():
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    assert set(tools) == {"plain", "awaited"}
    assert tools["plain"].description == "A plain function."
    assert tools["plain"].input_schema["required"] == ["word"]
