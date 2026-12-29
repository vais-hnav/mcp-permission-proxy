import unittest

from mcp.types import CallToolResult, TextContent

from lab.experiment import CASES, RECORDING, check_reply, recording, run_lab


class LabTests(unittest.IsolatedAsyncioTestCase):
    def test_denial_after_execution_fails_the_experiment(self):
        deletion = next(case for case in CASES if case.tool == "delete_ticket")
        late_denial = CallToolResult(
            content=[TextContent(text="Denied by policy (unlisted_tool)")], is_error=True
        )
        with self.assertRaisesRegex(RuntimeError, "denied call reached the handler"):
            check_reply(deletion, True, late_denial, [{"outcome": "deleted"}])

    async def test_published_evidence_matches_live_stdio_run(self):
        actual = recording(await run_lab())
        self.assertEqual(
            actual,
            RECORDING.read_text(encoding="utf-8"),
            "Review changed behavior before running python -m lab --record",
        )
