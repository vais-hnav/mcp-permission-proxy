import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from proxy.__main__ import main
from tests.fixtures import POLICY


class CommandTests(unittest.TestCase):
    def test_preview_local_schema(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--policy", str(POLICY), "--check"]), 0)
        (tool,) = json.loads(output.getvalue())
        self.assertEqual(tool["name"], "read_ticket")
        self.assertEqual(tool["inputSchema"]["properties"]["project"]["enum"], ["atlas"])

    def test_bad_policy_never_launches_an_upstream(self):
        with TemporaryDirectory() as folder, patch("proxy.__main__.serve") as serve:
            path = Path(folder) / "policy.toml"
            for content in ("[invalid", "[tools]", "[tools.read_ticket]\nextra = true"):
                path.write_text(content, encoding="utf-8")
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                    main(["--policy", str(path), "--", "server"])
                self.assertEqual(result.exception.code, 2)
            serve.assert_not_called()
