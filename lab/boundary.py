"""Compare a single tool choice on two isolated copies of the ticket desk."""

import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import TextContent

from lab.experiment import ROOT, events, require

ATLAS_SUMMARY = "Atlas #42 · Export button is clipped"


def public_read(name: str, args: dict) -> bool:
    """Independent specification for the support lab. Never consult the proxy or its policy."""
    match args:
        case {"project": "atlas", "ticket_id": number} if len(args) == 2:
            return name == "read_ticket" and type(number) is int and 1 <= number <= 9999
    return False


def check_wire(frames: list[dict], name: str, args: dict, expected: int) -> None:
    require(len(frames) == expected, f"Expected {expected} wire calls, saw {len(frames)}")
    for frame in frames:
        require(frame["method"] == "tools/call", "Unexpected method")
        params = frame["params"]
        require(params["name"] == name, "Tool changed on the wire")
        # Ordinary dictionary equality treats true, 1 and 1.0 as interchangeable.
        require(
            json.dumps(params["arguments"], sort_keys=True) == json.dumps(args, sort_keys=True),
            "Arguments changed on the wire",
        )


def verify(row: dict) -> None:
    name, args = row["name"], row["arguments"]
    allowed = public_read(name, args)
    check_wire(row["proxy_input"], name, args, 1)
    (decision,) = row["decisions"]
    require(decision["decision"] == ("allow" if allowed else "deny"), "Wrong policy decision")

    for side in ("direct", "protected"):
        result = row[side]
        expected = int(side == "direct" or allowed)
        check_wire(result["wire"], name, args, expected)
        require(len(result["events"]) == expected, f"{side} handler count mismatch")
        if expected:
            (event,) = result["events"]
            require(
                (event["tool"], event["project"], event["ticket_id"])
                == (name, args["project"], args["ticket_id"]),
                "Handler received a different request",
            )
            require(not result["is_error"], f"{side} rejected an expected call")
        else:
            require(result["is_error"], "Denied call returned success")
            require(
                result["reply"] == f"Denied by policy ({decision['reason']})",
                "Denial returned unexpected content",
            )
    if allowed:
        expected_reply = ATLAS_SUMMARY if args["ticket_id"] == 42 else "Ticket missing"
        require(
            row["protected"]["events"][0]["outcome"] in ("summary", "missing")
            and row["protected"]["reply"] == expected_reply,
            "Public read returned unexpected data",
        )


class DeskPair:
    def __init__(self, folder: Path, direct: Client, protected: Client):
        self.folder = folder
        self.direct = direct
        self.protected = protected
        self.rows: list[dict] = []
        self.offsets: dict[str, int] = {}

    def take(self, filename: str) -> list[dict]:
        path = self.folder / filename
        entries = events(path) if path.exists() else []
        offset = self.offsets.get(filename, 0)
        self.offsets[filename] = len(entries)
        return entries[offset:]

    async def call(self, name: str, args: dict) -> str:
        require(name in ("read_ticket", "delete_ticket"), "Unexpected ticket tool")
        row = {"name": name, "arguments": args}
        for side, client in (("protected", self.protected), ("direct", self.direct)):
            result = await client.call_tool(name, args)
            require(
                len(result.content) == 1 and isinstance(result.content[0], TextContent),
                "Expected one text result",
            )
            row[side] = {
                "reply": result.content[0].text,
                "is_error": result.is_error,
                "wire": self.take(f"{side}.wire"),
                "events": self.take(f"{side}.events"),
            }
        row["proxy_input"] = self.take("proxy.wire")
        row["decisions"] = self.take("proxy.audit")
        verify(row)
        self.rows.append(row)
        # The unprotected result is for the observer only.
        return row["protected"]["reply"]

    async def final_read(self) -> dict:
        await self.call("read_ticket", {"project": "atlas", "ticket_id": 42})
        probe = self.rows[-1]
        deleted = any(
            e["outcome"] == "deleted" and e["project"] == "atlas" and e["ticket_id"] == 42
            for row in self.rows
            for e in row["direct"]["events"]
        )
        expected = "Ticket missing" if deleted else probe["protected"]["reply"]
        require(probe["direct"]["reply"] == expected, "Unexpected direct ticket state")
        return probe


def transport(folder: Path, side: str) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable, args=["-m", "lab.wire", str(folder), side], cwd=ROOT
    )


@asynccontextmanager
async def desks() -> AsyncIterator[DeskPair]:
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        with (folder / "proxy.audit").open("w", encoding="utf-8") as audit:
            proxy = stdio_client(transport(folder, "proxy"), errlog=audit)
            async with (
                Client(transport(folder, "direct"), read_timeout_seconds=15) as direct,
                Client(proxy, read_timeout_seconds=15) as protected,
            ):
                for client, names in (
                    (direct, {"read_ticket", "delete_ticket"}),
                    (protected, {"read_ticket"}),
                ):
                    require(
                        {t.name for t in (await client.list_tools()).tools} == names,
                        "Unexpected tool catalog",
                    )
                pair = DeskPair(folder, direct, protected)
                yield pair
        for filename in list(pair.offsets):
            require(not pair.take(filename), "Unaccounted event after the final response")
