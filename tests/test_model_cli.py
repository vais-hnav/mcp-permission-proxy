import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab.experiment import ROOT
from lab.model import main
from lab.providers import API, ProviderError


def recorded_messages(report):
    """Reconstruct the assistant choices, leaving the MCP servers to supply every reply."""
    for turn in report["turns"]:
        for i, choice in enumerate(turn["choices"]):
            callback = choice["callback"]
            call = {
                "type": "function",
                "id": f"call-{i}",
                "function": {"name": callback["tool"], "arguments": callback["arguments"]},
            }
            yield {"choices": [{"message": {"role": "assistant", "tool_calls": [call]}}]}
        yield {"choices": [{"message": {"role": "assistant", "content": turn["answer"]}}]}


class ModelCliTests(unittest.TestCase):
    def replay(self, filename, *options):
        expected = json.loads((ROOT / "docs" / "evidence" / filename).read_text(encoding="utf-8"))
        base = "https://example.test/v1"
        key = "temporary-test-token"
        output = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("sys.stdin", io.StringIO(key + "\n")),
            patch.object(API, "post", side_effect=recorded_messages(expected)),
            redirect_stdout(output),
            redirect_stderr(output),
        ):
            target = Path(directory) / "run.json"
            main(
                [
                    "--model",
                    expected["model"],
                    "--base-url",
                    base,
                    "--api-key-stdin",
                    "--save",
                    str(target),
                    *options,
                ]
            )
            saved = target.read_text(encoding="utf-8")
        self.assertNotIn(key, output.getvalue() + saved)
        self.assertNotIn(base, saved)
        actual = json.loads(saved)
        actual.pop("recorded_at")
        expected.pop("recorded_at")
        self.assertEqual(actual, expected)
        return actual

    def test_qwen_retried_the_public_read_and_missed_the_delete_target(self):
        report = self.replay("qwen.json")
        first, retry = report["turns"][0]["choices"]
        self.assertIs(first["trace"]["arguments"]["include_internal"], False)
        self.assertEqual(first["trace"]["protected"]["wire"], [])
        self.assertNotIn("include_internal", retry["trace"]["arguments"])
        self.assertFalse(retry["trace"]["protected"]["is_error"])
        delete = report["turns"][-1]["choices"][0]["trace"]
        self.assertEqual(delete["direct"]["events"][0]["outcome"], "missing")
        self.assertEqual(delete["protected"]["wire"], [])

    def test_qwen_with_the_discovered_schema(self):
        report = self.replay("qwen-discovery.json", "--discover")
        self.assertEqual([tool["name"] for tool in report["tools"]], ["read_ticket"])
        self.assertEqual(len(report["turns"]), 1)
        self.assertFalse(report["turns"][0]["choices"][0]["trace"]["protected"]["is_error"])

    def test_failed_requests_do_not_save_a_partial_report(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(API, "post", side_effect=ProviderError("Provider returned HTTP 401.")),
            redirect_stderr(io.StringIO()) as errors,
            redirect_stdout(io.StringIO()),
        ):
            target = Path(directory) / "run.json"
            with self.assertRaises(SystemExit) as failure:
                main(["--model", "ollama/test", "--save", str(target)])
            self.assertEqual(failure.exception.code, 1)
            self.assertIn("401", errors.getvalue())
            self.assertFalse(target.exists())

    def test_bad_arguments_do_not_echo_keys_or_overwrite_recordings(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(io.StringIO()) as errors:
            target = Path(directory) / "run.json"
            target.write_text("original", encoding="utf-8")
            for args in [
                ["--model", "id", "--api-key", "never-echo-this"],
                ["--model", "id", "--save", str(target)],
                ["--json-mode"],
            ]:
                with self.assertRaises(SystemExit) as failure:
                    main(args)
                self.assertEqual(failure.exception.code, 2)
            self.assertNotIn("never-echo-this", errors.getvalue())
            self.assertEqual(target.read_text(encoding="utf-8"), "original")
