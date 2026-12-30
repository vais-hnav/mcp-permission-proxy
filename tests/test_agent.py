import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from proxy.agent import checked_call, main, select_call
from proxy.policy import Policy
from proxy.providers import API, ConsentRequired, ProviderError, endpoint
from tests.fixtures import POLICY

CALL = {"tool": "read_ticket", "arguments": {"project": "atlas", "ticket_id": 42}}


class SelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_request_needs_explicit_consent_and_produces_only_one_call(self):
        api = API(endpoint("gemini/test", None), "fake-key")
        response = {
            "choices": [
                {
                    "message": {"role": "assistant", "content": json.dumps(CALL)},
                    "finish_reason": "stop",
                }
            ]
        }
        policy = Policy.load(POLICY)
        with patch.object(API, "post", return_value=response) as post:
            with self.assertRaises(ConsentRequired):
                await select_call(policy, "read", api=api)
            post.assert_not_called()
            self.assertEqual(await select_call(policy, "read", api=api, allow_hosted=True), CALL)
            post.assert_called_once()
            self.assertNotIn("fake-key", str(post.call_args))

    def test_denies_unlisted_ambiguous_malformed_or_wrong_scope_calls(self):
        original = json.dumps(CALL)
        for raw in (
            original.replace("atlas", "orion"),
            original.replace("read_ticket", "delete_ticket"),
            original.replace("42", "true"),
            original.replace("42", '42, "ticket_id": 42'),
            json.dumps([CALL, CALL]),
            json.dumps({**CALL, "command": ["arbitrary"]}),
        ):
            with self.assertRaises(ProviderError):
                checked_call(Policy.load(POLICY), raw)


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        proposal = directory / "call.json"
        proposal.write_text(json.dumps(CALL))
        self.argv = ["--policy", str(POLICY), "--proposal", str(proposal)]
        self.server = ["--", sys.executable, "-m", "lab.tickets"]

    def test_preview_cancel_and_piped_input_never_launch_anything(self):
        with patch("proxy.agent._dispatch") as dispatch, redirect_stdout(io.StringIO()):
            self.assertEqual(main(self.argv), 0)
            with (
                patch("sys.stdout.isatty", return_value=True),
                patch("sys.stdin.isatty", return_value=True),
            ):
                with patch("builtins.input", return_value="no"):
                    self.assertEqual(main(self.argv + self.server), 1)
            with patch("sys.stdin", io.StringIO("execute\n")), patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit):
                    main(self.argv + self.server)
            dispatch.assert_not_called()

    def test_confirmed_call_runs_via_real_stdio_proxy(self):
        with (
            redirect_stdout(io.StringIO()) as out,
            patch("sys.stdout.isatty", return_value=True),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="execute"),
        ):
            self.assertEqual(main(self.argv + self.server), 0)
        self.assertIn("Export button is clipped", out.getvalue())
