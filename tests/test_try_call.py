import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lab.try_call import try_call
from tests.fixtures import ATLAS, POLICY


class TryCallTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_projects_without_changing_the_server(self):
        request = {**ATLAS, "project": "orion"}
        denied = await try_call(POLICY, "read_ticket", request)
        self.assertEqual(denied, ("deny", "Denied by policy (outside_scope)", 0))
        with TemporaryDirectory() as temp:
            path = Path(temp) / "orion.toml"
            path.write_text(
                '[tools.read_ticket]\ndescription = "Read Orion"\n'
                '[tools.read_ticket.arguments]\nproject = ["orion"]\n'
                "ticket_id = { min = 1, max = 9999 }\n",
                encoding="utf-8",
            )
            decision, text, count = await try_call(path, "read_ticket", request)
        self.assertEqual(decision, "allow")
        self.assertIn("Orion #42", text)
        self.assertEqual(count, 1)
