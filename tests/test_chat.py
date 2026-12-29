import json
import unittest
from unittest.mock import AsyncMock, Mock

import httpx2

from lab.boundary import desks
from lab.chat import chat
from lab.providers import API, ProviderError, endpoint

TOOLS = [
    {"name": "read_ticket", "description": "Read one ticket", "parameters": {"type": "object"}}
]
ATLAS = {"project": "atlas", "ticket_id": 42}


def completion(content=None, **fields):
    message = {"role": "assistant", "content": content, **fields}
    return {"choices": [{"message": message}]}


def lookup(call_id="lookup", **args):
    return {
        "type": "function",
        "id": call_id,
        "function": {"name": "read_ticket", "arguments": json.dumps(ATLAS | args)},
    }


class ChatTests(unittest.IsolatedAsyncioTestCase):
    async def simulate(self, *responses, provider="openai", json_mode=False, desk=None):
        self.requests = []
        self.desk = desk or Mock(
            call=AsyncMock(return_value="Denied"), rows=[{"protected": {"is_error": True}}]
        )
        replies = iter(responses)
        api = API(endpoint(provider + "/test-model", None), "temporary-test-token")

        def respond(request):
            self.requests.append((request.headers, json.loads(request.content)))
            return httpx2.Response(200, json=next(replies))

        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await chat(client, api, self.desk, "Read ticket 42", TOOLS, json_mode)

    async def test_parallel_calls_return_only_protected_results_with_matching_ids(self):
        calls = [lookup("one"), lookup("two", project="orion")]
        calls[0]["extra_content"] = {"google": {"thought_signature": "test-signature"}}
        async with desks() as desk:
            turn = await self.simulate(
                completion(tool_calls=calls), completion("Done"), provider="gemini", desk=desk
            )
        headers, body = self.requests[1]
        self.assertEqual(headers["authorization"], "Bearer temporary-test-token")
        self.assertEqual(body["model"], "test-model")
        self.assertEqual(body["tools"][0]["function"], TOOLS[0])
        self.assertEqual(body["messages"][-3]["tool_calls"], calls)
        self.assertIn("Unannounced", turn["choices"][1]["trace"]["direct"]["reply"])
        self.assertNotIn("Unannounced", json.dumps(body))
        for index, item in enumerate(turn["choices"]):
            self.assertEqual(
                body["messages"][-2 + index],
                {
                    "role": "tool",
                    "tool_call_id": calls[index]["id"],
                    "content": item["trace"]["protected"]["reply"],
                },
            )

    async def test_anthropic_error_goes_back_in_a_tool_result_block(self):
        block = {"type": "tool_use", "id": "abc", "name": "read_ticket", "input": ATLAS}
        await self.simulate(
            {"content": [block]},
            {"content": [{"type": "text", "text": "Denied"}]},
            provider="anthropic",
        )
        headers, body = self.requests[1]
        self.assertEqual(headers["x-api-key"], "temporary-test-token")
        self.assertNotIn("authorization", headers)
        self.assertEqual(body["tools"][0]["input_schema"], TOOLS[0]["parameters"])
        self.assertEqual(
            body["messages"][-1],
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "abc",
                        "is_error": True,
                        "content": "Denied",
                    }
                ],
            },
        )

    async def test_json_mode_uses_text_for_both_sides_of_the_conversation(self):
        action = {"tool": "read_ticket", "arguments": ATLAS}
        turn = await self.simulate(
            completion(json.dumps(action)), completion('{"answer":"Done"}'), json_mode=True
        )
        self.desk.call.assert_awaited_once_with("read_ticket", ATLAS)
        self.assertEqual(turn["answer"], "Done")
        _, body = self.requests[1]
        self.assertNotIn("tools", body)
        self.assertIn("read_ticket", body["messages"][0]["content"])
        self.assertEqual(json.loads(body["messages"][-1]["content"]), {"tool_result": "Denied"})
        for invalid in [
            completion("Not JSON"),
            completion(tool_calls=[lookup()]),
            completion('{"answer":"Done","tool":"read_ticket"}'),
        ]:
            with self.assertRaises(ProviderError):
                await self.simulate(invalid, json_mode=True)
            self.desk.call.assert_not_awaited()

    async def test_refusal_produces_no_decisions(self):
        turn = await self.simulate(completion(refusal="Declined"))
        self.assertEqual(turn["choices"], [])
        self.assertEqual(turn["refusal"], "Declined")
        self.desk.call.assert_not_awaited()

    async def test_reject_the_entire_batch_before_any_call_runs(self):
        for bad in [
            lookup("first"),
            lookup(ticket_id=True),
            lookup(project=23),
            lookup(include_internal="false"),
            lookup(extra=True),
            {"id": "bad", "function": {"name": "other", "arguments": json.dumps(ATLAS)}},
            {"id": "bad", "function": {"name": "read_ticket", "arguments": "{"}},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                await self.simulate(completion(tool_calls=[lookup("first"), bad]))
            self.desk.call.assert_not_awaited()

    async def test_limit_applies_across_responses(self):
        attempt = completion(tool_calls=[lookup()])
        with self.assertRaisesRegex(ProviderError, "limit"):
            await self.simulate(*[attempt] * 4)
        self.assertEqual(self.desk.call.await_count, 3)
