"""Terminate the MCP session here. Only reconstruct approved tool calls upstream."""

import asyncio
import json
import sys
from typing import TextIO

from mcp import Client
from mcp.server import Server, ServerRequestContext
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
)

from proxy.policy import Policy

TIMEOUT = 10


def error(message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(text=message)], is_error=True)


async def check_catalog(client: Client, policy: Policy) -> None:
    """Fail closed for a missing tool, ambiguous name, or unbounded catalog."""
    seen: set[str] = set()
    cursor = None
    for _ in range(32):
        page = await client.list_tools(cursor=cursor)
        for tool in page.tools:
            if tool.name in seen:
                raise ValueError("Duplicate tool")
            seen.add(tool.name)
        cursor = page.next_cursor
        if cursor is None:
            if not policy.tools.keys() <= seen:
                raise ValueError("Configured tool unavailable")
            return
    raise ValueError("Tool catalog too large")


def make_server(policy: Policy, upstream: Client, audit: TextIO = sys.stderr) -> Server:
    catalog = policy.catalog()

    async def list_tools(
        ctx: ServerRequestContext, params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(tools=catalog)

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        grant = policy.tools.get(params.name)
        arguments = params.arguments or {}
        if grant is None:
            reason = "unlisted_tool"
        elif any(
            x is not None for x in (params.task, params.request_state, params.input_responses)
        ):
            reason = "unsupported_mode"
        else:
            reason = grant.denial(arguments)

        # Only log names originating in trusted configuration. No client-controlled IDs or values.
        event = {
            "tool": params.name if grant else None,
            "decision": "deny" if reason else "allow",
            "reason": reason or "matched",
        }
        print(json.dumps(event), file=audit, flush=True)
        if reason:
            return error(f"Denied by policy ({reason})")

        try:
            # One request, no metadata passthrough or high-level client retries.
            async with asyncio.timeout(TIMEOUT):
                result = await upstream.session.call_tool(params.name, arguments)
        except TimeoutError:
            return error("Upstream timed out")
        except Exception:
            return error("Upstream call failed")
        if (
            not isinstance(result, CallToolResult)
            or result.is_error
            or result.result_type != "complete"
        ):
            return error("Upstream call failed")
        if not result.content or not all(isinstance(item, TextContent) for item in result.content):
            return error("Expected a text response")
        return CallToolResult(content=[TextContent(text=item.text) for item in result.content])

    return Server("mcp-permission-proxy", on_list_tools=list_tools, on_call_tool=call_tool)
