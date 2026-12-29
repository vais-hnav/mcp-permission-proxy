import unittest

from pydantic import ValidationError

from proxy.policy import Policy
from tests.fixtures import ATLAS, POLICY


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.grant = Policy.load(POLICY).tools["read_ticket"]

    def test_exact_arguments_required(self):
        for args, reason in [
            ({}, "missing_argument"),
            ({"project": "atlas"}, "missing_argument"),
            ({**ATLAS, "include_internal": False}, "extra_argument"),
            ({**ATLAS, "role": "admin"}, "extra_argument"),
        ]:
            with self.subTest(arguments=args):
                self.assertEqual(self.grant.denial(args), reason)

    def test_no_scope_coercion(self):
        for project in ("orion", "Atlas", "atlas ", "atlas\n", ["atlas"], {}, None, True, 1):
            with self.subTest(project=project):
                self.assertEqual(self.grant.denial({**ATLAS, "project": project}), "outside_scope")

    def test_strict_integer_bounds(self):
        for ticket in (1, 9999, 42):
            self.assertIsNone(self.grant.denial({**ATLAS, "ticket_id": ticket}))
        for ticket in (-1, 0, 10_000, True, 1.0, "42", None, [42], {"value": 42}):
            with self.subTest(ticket=ticket):
                self.assertEqual(
                    self.grant.denial({**ATLAS, "ticket_id": ticket}), "invalid_integer"
                )

    def test_invalid_configurations_refuse_to_load(self):
        grant = self.grant.model_dump()
        for config in [
            {},
            {"tools": {}},
            {"tools": {"read_ticket": grant}, "fallback": "allow"},
            {"tools": {"*": grant}},
            {"tools": {"read_ticket": {**grant, "argments": {}}}},
            *[
                {"tools": {"read": {"description": "Read", "arguments": {"id": rule}}}}
                for rule in (
                    [],
                    [""],
                    [1],
                    ["atlas", "atlas"],
                    True,
                    {"min": 1},
                    {"min": 9, "max": 8},
                    {"min": True, "max": 9},
                    {"min": 1, "max": 2, "optional": True},
                )
            ],
        ]:
            with self.subTest(config=config), self.assertRaises(ValidationError):
                Policy.model_validate(config)

    def test_denies_unexpected_fields_on_zero_argument_tools(self):
        policy = Policy.model_validate(
            {"tools": {"ping": {"description": "Ping", "arguments": {}}}}
        )
        grant = policy.tools["ping"]
        self.assertIsNone(grant.denial({}))
        self.assertEqual(grant.denial({"id": 1}), "extra_argument")

    def test_scopes_are_per_tool(self):
        atlas = self.grant.model_dump()
        orion = self.grant.model_dump()
        orion["arguments"]["project"] = ["orion", "ursa"]
        policy = Policy.model_validate({"tools": {"first": atlas, "second": orion}})
        self.assertIsNone(policy.tools["first"].denial(ATLAS))
        self.assertEqual(policy.tools["second"].denial(ATLAS), "outside_scope")
        for project in ("orion", "ursa"):
            request = {**ATLAS, "project": project}
            self.assertEqual(policy.tools["first"].denial(request), "outside_scope")
            self.assertIsNone(policy.tools["second"].denial(request))
