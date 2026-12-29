import asyncio
import io
import json
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

from mcp import Client
from mcp.types import (
    CallToolResult,
    ImageContent,
    ListToolsResult,
    RequestParamsMeta,
    TextContent,
    Tool,
)

from proxy.policy import Policy
from proxy.server import check_catalog, make_server
from tests.fixtures import ATLAS, POLICY


def page(*names, cursor=None):
    tools = [Tool(name=n, input_schema={"type": "object"}) for n in names]
    return ListToolsResult(tools=tools, next_cursor=cursor)


class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_pagination(self):
        client = Mock(
            list_tools=AsyncMock(side_effect=[page("delete", cursor="2"), page("read_ticket")])
        )
        await check_catalog(client, Policy.load(POLICY))
        self.assertEqual(client.list_tools.await_args_list, [call(cursor=None), call(cursor="2")])

    async def test_missing_ambiguous_and_endless_catalogs_fail_closed(self):
        for pages in [
            [page("delete")],
            [page("read_ticket", cursor="2"), page("read_ticket")],
            [page(cursor="again")] * 32,
        ]:
            client = Mock(list_tools=AsyncMock(side_effect=pages))
            with self.subTest(pages=len(pages)), self.assertRaises(ValueError):
                await check_catalog(client, Policy.load(POLICY))


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.audit = io.StringIO()
        self.upstream = Mock()
        self.invoke = AsyncMock(return_value=CallToolResult(content=[TextContent(text="ok")]))
        self.upstream.session.call_tool = self.invoke
        self.server = make_server(Policy.load(POLICY), self.upstream, self.audit)

    async def test_catalog_is_locally_scoped(self):
        async with Client(self.server) as client:
            tools = (await client.list_tools()).tools
            self.assertIsNone(client.server_capabilities.resources)
            self.assertIsNone(client.server_capabilities.prompts)
        self.assertEqual([tool.name for tool in tools], ["read_ticket"])
        schema = tools[0].input_schema
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["project"]["enum"], ["atlas"])
        self.assertCountEqual(schema["required"], ATLAS)

    async def test_hidden_call_before_discovery_and_sensitive_log_values(self):
        async with Client(self.server, mode="legacy") as client:
            for name, args in [
                ("sensitive-name", ATLAS),
                ("read_ticket", {**ATLAS, "project": "sensitive-project"}),
                ("read_ticket", {**ATLAS, "ticket_id": True}),
                ("read_ticket", {**ATLAS, "sensitive-key": "sensitive-value"}),
                ("read_ticket", {}),
            ]:
                result = await client.call_tool(name, args)
                self.assertTrue(result.is_error)
                self.assertNotIn("sensitive", str(result))
        self.invoke.assert_not_awaited()
        log = self.audit.getvalue()
        self.assertNotIn("sensitive", log)
        self.assertNotIn("atlas", log)
        self.assertEqual(len(log.splitlines()), 5)
        self.assertIsNone(json.loads(log.splitlines()[0])["tool"])

    async def test_continuation_state_cannot_bypass_authorization(self):
        async with Client(self.server) as client:
            result = await client.call_tool("read_ticket", ATLAS, request_state="opaque")
        self.assertTrue(result.is_error)
        self.assertIn("unsupported_mode", result.content[0].text)
        self.invoke.assert_not_awaited()

    async def test_request_and_response_metadata_do_not_cross_the_proxy(self):
        self.invoke.return_value = CallToolResult(
            content=[TextContent(text="ok", meta={"secret": "note"})],
            structured_content={"secret": "internal"},
            meta={"secret": "debug"},
        )
        async with Client(self.server) as client:
            result = await client.call_tool(
                "read_ticket", ATLAS, meta=RequestParamsMeta(role="admin")
            )
        self.invoke.assert_awaited_once_with("read_ticket", ATLAS)
        self.assertEqual(result.content[0].text, "ok")
        self.assertNotIn("secret", str(result))
        self.assertNotIn("admin", self.audit.getvalue())

    async def test_timeout_error_and_nontext_content_are_not_relayed_or_retried(self):
        self.invoke.side_effect = [
            RuntimeError("sensitive path"),
            CallToolResult(content=[TextContent(text="sensitive data")], is_error=True),
            CallToolResult(content=[ImageContent(data="AA==", mime_type="image/png")]),
            CallToolResult(content=[]),
        ]
        async with Client(self.server) as client:
            for _ in range(4):
                result = await client.call_tool("read_ticket", ATLAS)
                self.assertTrue(result.is_error)
                self.assertNotIn("sensitive", str(result))

            async def stall(*args):
                await asyncio.sleep(10)

            self.invoke.side_effect = stall
            with patch("proxy.server.TIMEOUT", 0.02):
                result = await client.call_tool("read_ticket", ATLAS)
                self.assertTrue(result.is_error)
                self.assertIn("timed out", result.content[0].text)
        self.assertEqual(self.invoke.await_count, 5)

    async def test_concurrent_requests_stay_separate(self):
        async with Client(self.server) as client:
            results = await asyncio.gather(
                *(
                    client.call_tool("read_ticket", {**ATLAS, "project": name})
                    for name in ["atlas", "orion"] * 8
                )
            )
        self.assertEqual([r.is_error for r in results], [False, True] * 8)
        self.assertEqual(self.invoke.await_args_list, [call("read_ticket", ATLAS)] * 8)
