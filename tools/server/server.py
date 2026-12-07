"""What the MCP servers share: tools that reply in plain text, and refusals that are replies."""

import asyncio
import functools
import inspect
from datetime import datetime, timedelta

from mcp.server.mcpserver import MCPServer


class Refused(Exception):
    """A request turned down, with why, for the user: the tool's reply. A ToolError is an instruction to the model."""


CONFIRM_FOR = timedelta(minutes=10)  # a "sim" must answer the question the user just read
asked = {}  # each change awaiting confirmation, and when it was asked


def confirm(change, confirmed):
    """Whether to apply `change`: only once the user was asked exactly this, a moment ago."""
    at = datetime.now()
    if confirmed and at - asked.get(change, datetime.min) <= CONFIRM_FOR:
        del asked[change]
        return True
    asked[change] = at
    return False


def server(name):
    """The MCP server `name` and its `tool` decorator. A plain function runs in a thread, one at a time, so its files
    and network never stall the server. A coroutine keeps its own locks."""
    mcp, lock = MCPServer(name), asyncio.Lock()

    def tool(fn):
        @functools.wraps(fn)
        async def reply(*args, **kwargs):
            try:
                if inspect.iscoroutinefunction(fn):
                    return await fn(*args, **kwargs)
                async with lock:
                    return await asyncio.to_thread(fn, *args, **kwargs)
            except Refused as e:
                return str(e)

        return mcp.tool(structured_output=False)(
            reply
        )  # plain text for the user: a structured copy would only double it

    return mcp, tool
