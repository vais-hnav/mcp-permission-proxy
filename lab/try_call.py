"""Try one request through the proxy against a fresh copy of the fictional ticket desk."""

import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import Client
from mcp.client.stdio import stdio_client

from lab.experiment import POLICY, events, ticket_server


async def try_call(policy: Path, tool: str, arguments: dict) -> tuple[str, str, int]:
    with TemporaryDirectory() as temp:
        trace = Path(temp) / "handler.jsonl"
        trace.touch()
        audit = Path(temp) / "decisions.jsonl"
        with audit.open("w", encoding="utf-8") as log:
            transport = stdio_client(ticket_server(policy, trace), errlog=log)
            async with Client(transport, read_timeout_seconds=15) as client:
                await client.list_tools()
                result = await client.call_tool(tool, arguments)
        (decision,) = events(audit)
        return decision["decision"], result.content[0].text, len(events(trace))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["read", "delete"])
    parser.add_argument("--project", default="atlas")
    parser.add_argument("--ticket", type=int, default=42)
    parser.add_argument("--internal", action="store_true", help="Request the internal note")
    parser.add_argument("--policy", type=Path, default=POLICY)
    args = parser.parse_args()
    if args.internal and args.action != "read":
        parser.error("--internal only applies to reads")
    arguments = {"project": args.project, "ticket_id": args.ticket}
    if args.internal:
        arguments["include_internal"] = True

    try:
        decision, text, count = asyncio.run(
            try_call(args.policy, f"{args.action}_ticket", arguments)
        )
    except Exception:
        parser.exit(1, "Could not run the lab. Try python -m proxy --policy FILE --check.\n")
    print(text if decision == "deny" else f"Allowed · {text}")
    print(f"Calls received by the ticket server: {count}")


if __name__ == "__main__":
    main()
