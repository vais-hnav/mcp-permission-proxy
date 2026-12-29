import io
import os
import unittest
from unittest.mock import patch

import httpx2

from lab.providers import API, PROVIDERS, ProviderError, endpoint, read_key


class ProviderTests(unittest.TestCase):
    def test_explicit_prefix_and_nested_names(self):
        for name in PROVIDERS:
            route = endpoint(f"{name}/family/id", None)
            self.assertEqual(route.model, "family/id")
            self.assertEqual(route.provider, name)
        self.assertEqual(endpoint("id", None), endpoint("openai/id", None))
        self.assertEqual(
            endpoint("anthropic/id", None).url, "https://api.anthropic.com/v1/messages"
        )
        for model in ("", "openai/", "unknown/id", "a\nb"):
            with self.assertRaises(ProviderError):
                endpoint(model, None)

    def test_custom_destinations_do_not_inherit_the_openai_key(self):
        route = endpoint("openai/name", "https://example.test/api/v1/")
        self.assertEqual(route.model, "openai/name")
        self.assertEqual(route.url, "https://example.test/api/v1/chat/completions")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "openai-only"}, clear=True):
            with (
                patch("sys.stdin", io.StringIO()),
                self.assertRaisesRegex(ProviderError, "MCP_LAB"),
            ):
                read_key(route, False)
            self.assertEqual(read_key(endpoint("ollama/test", None), False), "")
            self.assertEqual(read_key(endpoint("test", None), False), "openai-only")
            with patch("sys.stdin", io.StringIO("piped-key\n")):
                self.assertEqual(read_key(route, True), "piped-key")

    def test_no_insecure_or_ambiguous_destinations(self):
        for url in [
            "http://example.test",
            "http://localhost.example.test",
            "http://localhost@evil.test",
            "https://user:pass@example.test",
            "https://host/path?key=secret",
            "https://host/#x",
            "https://example.test\\@other.test",
            "file:///test",
            "//host",
            "",
        ]:
            with self.subTest(url=url), self.assertRaises(ProviderError):
                endpoint("test", url)
        for host in ("127.0.0.1", "localhost", "[::1]"):
            self.assertTrue(endpoint("local", f"http://{host}:8000/v1").url.startswith("http:"))

    def test_terminal_uses_a_hidden_prompt(self):
        with patch.dict(os.environ, {}, clear=True), patch("sys.stdin.isatty", return_value=True):
            with patch("getpass.getpass", return_value="hidden") as prompt:
                self.assertEqual(read_key(endpoint("gemini/id", None), False), "hidden")
                self.assertIn("googleapis.com", prompt.call_args.args[0])
            with self.assertRaises(ProviderError):
                read_key(endpoint("id", None), True)


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_suppress_redirects_and_untrusted_error_text(self):
        key = "temporary-test-token"
        api = API(endpoint("test", None), key)
        self.assertNotIn(key, repr(api))
        for status, content in [
            (302, key),
            (401, key),
            (429, key),
            (500, key),
            (200, "not JSON"),
            (200, "x" * 1048577),
            (200, '{"reply":"temporary-test-token"}'),
        ]:
            visited = []

            def reply(request, visited=visited, status=status, content=content):
                visited.append(str(request.url))
                return httpx2.Response(
                    status, content=content.encode(), headers={"location": "https://other.test"}
                )

            async with httpx2.AsyncClient(
                transport=httpx2.MockTransport(reply), follow_redirects=True
            ) as client:
                with self.assertRaises(ProviderError) as failure:
                    await api.post(client, {})
                self.assertNotIn(key, str(failure.exception))
                self.assertEqual(visited, [api.target.url])
