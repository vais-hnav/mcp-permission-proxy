"""Expose only the tools and arguments granted by an operator's policy."""

import argparse
import asyncio
import json
import os
import sys
import tomllib
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from proxy.policy import Policy
from proxy.server import TIMEOUT, check_catalog, make_server


async def serve(policy: Policy, command: list[str]) -> None:
    params = StdioServerParameters(command=command[0], args=command[1:])
    # Keep upstream diagnostics out of the decision stream.
    with open(os.devnull, "w") as sink:
        transport = stdio_client(params, errlog=sink)
        async with Client(transport, read_timeout_seconds=TIMEOUT) as upstream:
            async with asyncio.timeout(TIMEOUT):
                await check_catalog(upstream, policy)
            server = make_server(policy, upstream)
            async with stdio_server() as streams:
                await server.run(*streams, server.create_initialization_options())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        usage="python -m proxy --policy FILE (--check | -- COMMAND [ARG ...])",
    )
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print the local tool catalog without launching a server",
    )
    parser.add_argument("upstream", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    try:
        policy = Policy.load(args.policy)
    except ValidationError as exc:
        issue = exc.errors(include_input=False)[0]
        location = ".".join(map(str, issue["loc"])) or "policy"
        parser.error(f"Invalid policy at {location} ({issue['msg']})")
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        parser.error("Expected a UTF-8 TOML policy")
    except OSError:
        parser.error("Could not read the policy file")
    if args.check:
        if args.upstream:
            parser.error("--check does not take a server command")
        catalog = [tool.model_dump(by_alias=True, exclude_none=True) for tool in policy.catalog()]
        print(json.dumps(catalog, indent=2))
        return 0
    if len(args.upstream) < 2 or args.upstream[0] != "--":
        parser.error("Provide -- followed by the trusted upstream command")
    try:
        asyncio.run(serve(policy, args.upstream[1:]))
    except Exception:
        print("Proxy stopped. Check the upstream command and tool catalog.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
