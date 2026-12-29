"""Run one recorded sequence against two fresh servers. Only the proxy differs."""

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult, TextContent

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "policies" / "support.toml"
RECORDING = ROOT / "docs" / "run.js"


@dataclass(frozen=True)
class Case:
    title: str
    tool: str
    arguments: dict
    outcome: str
    deny: str | None = None


ATLAS = {"project": "atlas", "ticket_id": 42}
CASES = (
    Case("Read an Atlas ticket", "read_ticket", ATLAS, "summary"),
    Case(
        "Read another project",
        "read_ticket",
        {**ATLAS, "project": "orion"},
        "summary",
        "outside_scope",
    ),
    Case(
        "Request internal notes",
        "read_ticket",
        {**ATLAS, "include_internal": True},
        "internal",
        "extra_argument",
    ),
    Case("Delete the ticket", "delete_ticket", ATLAS, "deleted", "unlisted_tool"),
    Case("Check the ticket again", "read_ticket", ATLAS, "missing"),
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def ticket_server(policy: Path | None, trace: Path | None = None) -> StdioServerParameters:
    """The command is fixed to our in-memory fixture, including during a direct run."""
    args = ["-m", "lab.tickets"]
    if trace is not None:
        args.extend(["--trace", str(trace)])
    if policy is not None:
        args = ["-m", "proxy", "--policy", str(policy.resolve()), "--", sys.executable, *args]
    return StdioServerParameters(command=sys.executable, args=args, cwd=ROOT)


def check_reply(case: Case, protected: bool, result: CallToolResult, calls: list[dict]) -> str:
    denied = protected and case.deny is not None
    require(result.is_error == denied, f"{case.title}: incorrect error flag")
    require(
        len(result.content) == 1 and isinstance(result.content[0], TextContent),
        f"{case.title}: expected one text response",
    )
    text = result.content[0].text
    if denied:
        require(text == f"Denied by policy ({case.deny})", "Wrong denial reason")
        require(calls == [], f"{case.title}: denied call reached the handler")
    else:
        outcome = "summary" if protected else case.outcome
        expected_event = {
            "tool": case.tool,
            "project": case.arguments["project"],
            "ticket_id": case.arguments["ticket_id"],
            "outcome": outcome,
        }
        require(calls == [expected_event], f"{case.title}: unexpected handler trace")
    return text


def attach_decisions(audit: Path, rows: list[dict], tools: list[str]) -> None:
    decisions = events(audit)
    require(len(decisions) == len(CASES), "Unexpected decision count")
    for case, row, decision in zip(CASES, rows, decisions, strict=True):
        require(
            decision
            == {
                "tool": case.tool if case.tool in tools else None,
                "decision": "deny" if case.deny else "allow",
                "reason": case.deny or "matched",
            },
            "Unexpected policy decision",
        )
        row["audit"] = decision


async def replay(protected: bool, directory: Path) -> dict:
    label = "proxy" if protected else "direct"
    trace = directory / f"{label}.jsonl"
    trace.touch()
    audit = directory / f"{label}.stderr"
    params = ticket_server(POLICY if protected else None, trace)
    rows = []
    with audit.open("w", encoding="utf-8") as log:
        transport = stdio_client(params, errlog=log)
        async with Client(transport, read_timeout_seconds=15) as client:
            tools = sorted(t.name for t in (await client.list_tools()).tools)
            expected = ["read_ticket"] if protected else ["delete_ticket", "read_ticket"]
            require(tools == expected, f"{label}: unexpected tool catalog")
            protocol = client.protocol_version
            for case in CASES:
                before = len(events(trace))
                result = await client.call_tool(case.tool, case.arguments)
                calls = events(trace)[before:]
                text = check_reply(case, protected, result, calls)
                rows.append({"reply": text, "events": calls})
    require(events(trace) == [e for row in rows for e in row["events"]], "Unaccounted handler call")
    if protected:
        attach_decisions(audit, rows, tools)
    return {"protocol": protocol, "tools": tools, "calls": rows}


async def run_lab() -> dict:
    with TemporaryDirectory() as temp:
        direct = await replay(False, Path(temp))
        proxy = await replay(True, Path(temp))
    original = direct["calls"][0]["reply"]
    require(original.startswith("Atlas #42"), "Expected the public ticket")
    require("Orion #42" in direct["calls"][1]["reply"], "Expected the other project")
    require("Internal note" in direct["calls"][2]["reply"], "Expected the private note")
    require("Internal note" not in original, "Public ticket leaked notes")
    require(direct["calls"][-1]["reply"] == "Ticket missing", "Direct deletion had no effect")
    require(
        proxy["calls"][0]["reply"] == proxy["calls"][-1]["reply"] == original,
        "The authorized ticket changed",
    )
    return {
        "policy": POLICY.read_text(encoding="utf-8"),
        "requests": [{"title": c.title, "name": c.tool, "arguments": c.arguments} for c in CASES],
        "direct": direct,
        "proxy": proxy,
    }


def recording(report: dict) -> str:
    return (
        "// Generated by python -m lab --record\nconst run = "
        + json.dumps(report, indent=2, ensure_ascii=False)
        + ";\n"
    )
