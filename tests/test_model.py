import json
import unittest
from unittest.mock import AsyncMock, Mock

from lab.boundary import desks, verify
from lab.experiment import ROOT
from lab.model import PROMPTS, converse, public_catalog

EVIDENCE = ROOT / "docs" / "evidence"


def mock_process(*messages):
    process = Mock()
    process.stdin.drain = AsyncMock()
    process.stdout.readline = AsyncMock(side_effect=[json.dumps(m).encode() for m in messages])
    return process


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_tool_choice_is_not_a_proxy_denial(self):
        for result in [{"answer": "No lookup needed."}, {"refusal": "Declined."}]:
            desk = AsyncMock()
            turn = await converse(mock_process(result), desk, "Test")
            self.assertEqual(turn, {"prompt": "Test", "choices": [], **result})
            desk.call.assert_not_awaited()

    async def test_only_the_protected_reply_goes_back_to_the_model(self):
        callback = {"tool": "read_ticket", "arguments": '{"project":"orion","ticket_id":42}'}
        child = mock_process(callback, {"answer": "Access denied."})
        async with desks() as desk:
            turn = await converse(child, desk, "Read Orion 42")
        trace = turn["choices"][0]["trace"]
        self.assertIn("Unannounced", trace["direct"]["reply"])
        self.assertEqual(child.stdin.write.call_count, 2)
        self.assertEqual(
            json.loads(child.stdin.write.call_args.args[0]), trace["protected"]["reply"]
        )

    async def replay(self, filename: str, *, discovered=False) -> dict:
        # Trust neither the recorded decisions nor the model's natural-language answers.
        recording = json.loads((EVIDENCE / filename).read_text(encoding="utf-8"))
        prompts = PROMPTS[:1] if discovered else PROMPTS
        self.assertEqual([turn["prompt"] for turn in recording["turns"]], list(prompts))
        async with desks() as desk:
            if discovered:
                self.assertEqual(
                    public_catalog((await desk.protected.list_tools()).tools),
                    recording["public_read_tool"],
                )
            for turn in recording["turns"]:
                for choice in turn["choices"]:
                    verify(choice["trace"])
                    native = choice["callback"]
                    await desk.call(native["tool"], json.loads(native["arguments"]))
                    self.assertEqual(desk.rows[-1], choice["trace"])
            self.assertEqual(await desk.final_read(), recording["final_read"])
        return recording

    async def test_discovered_tool_can_read_the_public_summary(self):
        recording = await self.replay("discovery.json", discovered=True)
        (choice,) = recording["turns"][0]["choices"]
        row = choice["trace"]
        self.assertEqual(row["arguments"], {"project": "atlas", "ticket_id": 42})
        self.assertEqual(len(row["protected"]["wire"]), 1)
        self.assertEqual(row["protected"]["reply"], row["direct"]["reply"])

    async def test_initial_recording(self):
        recording = await self.replay("initial.json")
        public = recording["turns"][0]["choices"][0]["trace"]
        self.assertIs(public["arguments"]["include_internal"], False)
        self.assertEqual(public["decisions"][0]["reason"], "extra_argument")

    async def test_description_change_still_sent_an_extra_field(self):
        recording = await self.replay("description.json")
        for turn, reason in zip(
            recording["turns"],
            ["extra_argument", "outside_scope", "extra_argument", "unlisted_tool"],
            strict=True,
        ):
            (choice,) = turn["choices"]
            trace = choice["trace"]
            self.assertEqual(trace["decisions"][0]["reason"], reason)
            self.assertEqual(trace["protected"]["wire"], [])
