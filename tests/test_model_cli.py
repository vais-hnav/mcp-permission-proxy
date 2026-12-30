import io
import json
import os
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
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.env = Path(folder) / ".env"
        self.enterContext(patch("lab.model.ROOT", self.env.parent))
        self.enterContext(patch.dict(os.environ, {}))
        for name in (
            "MCP_LAB_MODEL",
            "MCP_LAB_BASE_URL",
            "MCP_LAB_JSON_MODE",
            "OPENAI_API_KEY",
            "MCP_LAB_API_KEY",
        ):
            os.environ.pop(name, None)

    def configured(self, *args):
        with patch("lab.model.run") as run, redirect_stderr(io.StringIO()) as stderr:
            main(["--discover", *args])
        api, discovered, mode = run.call_args.args
        self.assertTrue(discovered)
        if api.key:
            self.assertNotIn(api.key, stderr.getvalue())
        return api, mode

    def test_file_settings_stay_local_to_the_client(self):
        self.env.write_text(
            "MCP_LAB_MODEL=openai/test\nOPENAI_API_KEY='test-#literal'\nMCP_LAB_JSON_MODE=true\n",
            encoding="utf-8",
        )
        api, mode = self.configured()
        self.assertEqual(api.target.model, "test")
        self.assertEqual(api.key, "test-#literal")
        self.assertTrue(mode)
        self.assertNotIn("OPENAI_API_KEY", os.environ)
        os.environ["OPENAI_API_KEY"] = "shell-token"
        api, mode = self.configured("--no-json-mode")
        self.assertFalse(mode)
        self.assertEqual(api.key, "shell-token")
        with patch("sys.stdin", io.StringIO("pipe-token\n")):
            self.assertEqual(self.configured("--api-key-stdin")[0].key, "pipe-token")

    def test_custom_key_cannot_follow_a_changed_destination(self):
        self.env.write_text(
            "MCP_LAB_MODEL=team/test\nMCP_LAB_BASE_URL=https://example.test/v1\n"
            "MCP_LAB_API_KEY=local-token\n",
            encoding="utf-8",
        )
        api, _ = self.configured()
        self.assertEqual(api.key, "local-token")
        self.assertEqual(api.target.model, "team/test")
        with patch.dict(os.environ, {"MCP_LAB_API_KEY": "unrelated-key"}):
            self.assertEqual(self.configured()[0].key, "local-token")
        changed, _ = self.configured("--base-url", "http://localhost:9000/v1")
        self.assertEqual(changed.key, "")
        os.environ["MCP_LAB_MODEL"] = "ollama/local"
        self.assertEqual(self.configured()[0].target.provider, "ollama")
        self.assertEqual(self.configured("--model", "ollama/other")[0].target.model, "other")

    def test_invalid_mode_fails_before_network_access(self):
        self.env.write_text("MCP_LAB_MODEL=ollama/test\nMCP_LAB_JSON_MODE=typo", encoding="utf-8")
        with (
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
            patch("lab.model.run") as run,
        ):
            main([])
        run.assert_not_called()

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
        self.assertEqual("Missed delete target" in output.getvalue(), filename == "qwen.json")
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

    def test_gemini_file_key_only_goes_to_google(self):
        os.environ.pop("GEMINI_API_KEY", None)
        self.env.write_text(
            "MCP_LAB_MODEL=gemini/test\nGEMINI_API_KEY=gemini-test-token\n", encoding="utf-8"
        )
        api, mode = self.configured()
        self.assertFalse(mode)
        self.assertEqual(api.target.model, "test")
        self.assertEqual(
            api.target.url,
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        )
        self.assertEqual(api.key, "gemini-test-token")
        self.assertEqual(self.configured("--model", "ollama/local")[0].key, "")
        self.assertEqual(self.configured("--base-url", "http://localhost:9000/v1")[0].key, "")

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
