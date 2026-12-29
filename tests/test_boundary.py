import unittest
from copy import deepcopy

from lab.boundary import desks, public_read, verify
from tests.fixtures import ATLAS


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    def test_reference_rule_accepts_only_public_atlas_reads(self):
        for ticket in (1, 42, 9999):
            self.assertTrue(public_read("read_ticket", {**ATLAS, "ticket_id": ticket}))
        for ticket in (True, 1.0, "42", 0, 10000):
            self.assertFalse(public_read("read_ticket", {**ATLAS, "ticket_id": ticket}))
        self.assertFalse(public_read("read_ticket", {**ATLAS, "project": "orion"}))
        self.assertFalse(public_read("read_ticket", {**ATLAS, "include_internal": False}))
        self.assertFalse(public_read("delete_ticket", ATLAS))

    async def test_detect_tampered_observations(self):
        async with desks() as desk:
            await desk.call("read_ticket", ATLAS)
            reply = await desk.call("delete_ticket", ATLAS)
            self.assertEqual(reply, "Denied by policy (unlisted_tool)")
            await desk.final_read()
        read, delete, probe = desk.rows
        self.assertEqual(probe["direct"]["reply"], "Ticket missing")
        self.assertEqual(probe["protected"]["reply"], read["protected"]["reply"])

        # Keep the denial and empty handler log intact, but let a request cross the wire.
        leaked = deepcopy(delete)
        leaked["protected"]["wire"] = delete["proxy_input"]
        with self.assertRaisesRegex(RuntimeError, "Expected 0 wire calls"):
            verify(leaked)

        changed = deepcopy(read)
        changed["protected"]["wire"][0]["params"]["arguments"]["ticket_id"] = 42.0
        with self.assertRaisesRegex(RuntimeError, "Arguments changed"):
            verify(changed)

        duplicate = deepcopy(read)
        duplicate["protected"]["wire"] *= 2
        with self.assertRaisesRegex(RuntimeError, "Expected 1 wire calls"):
            verify(duplicate)

        denied = deepcopy(read)
        denied["decisions"] = delete["decisions"]
        denied["protected"] = delete["protected"]
        with self.assertRaisesRegex(RuntimeError, "Wrong policy decision"):
            verify(denied)
