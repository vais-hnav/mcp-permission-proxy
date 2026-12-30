"""Select one policy-checked call. Execute only after a local human confirms it."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx2
from dotenv import dotenv_values
from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, TextContent

from .policy import Policy
from .providers import API, LOOPBACK, ConsentRequired, ProviderError, endpoint
from .server import TIMEOUT


def _configured() -> API:
    root = Path(__file__).resolve().parents[1]
    local = {}
    if (root / "pyproject.toml").is_file() and (root / ".env").is_file():
        with (root / ".env").open(encoding="utf-8-sig") as file:
            local = dotenv_values(stream=file, interpolate=False)

    source = os.environ if {"AI_MODEL", "MCP_LAB_MODEL"} & os.environ.keys() else local
    if "AI_MODEL" in source:
        model = source.get("AI_MODEL") or ""
        custom = model.startswith("custom/")
        base = source.get("AI_BASE_URL") if custom else None
        if custom and not base:
            raise ProviderError("Set AI_BASE_URL with the custom model.")
        key = source.get("AI_API_KEY")
        model = model.removeprefix("custom/")
    else:
        model = source.get("MCP_LAB_MODEL") or ""
        base = source.get("MCP_LAB_BASE_URL") or None
        key = source.get("MCP_LAB_API_KEY")
    target = endpoint(model, base)
    if not base:
        name = target.key_env
        key = os.environ.get(name, local.get(name)) if name else ""
    if not key and httpx2.URL(target.base).host not in LOOPBACK:
        raise ProviderError("Set the key for the configured provider.")
    if key and (not key.isascii() or not key.isprintable() or " " in key):
        raise ProviderError("Invalid API key format.")
    return API(target, key or "")


def _unique(pairs: list) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def checked_call(policy: Policy, raw: str) -> dict:
    """Reject ambiguous JSON, unlisted tools and arguments outside the policy."""
    try:
        call = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(call, dict) or call.keys() != {"tool", "arguments"}:
            raise ValueError
        grant = policy.tools.get(call["tool"])
        args = call["arguments"]
        if not grant or not isinstance(args, dict) or grant.denial(args):
            raise ValueError
        return call
    except (TypeError, ValueError, RecursionError):
        raise ProviderError("No valid, policy-permitted proposal. Nothing executed.") from None


async def select_call(
    policy: Policy, request: str, *, allow_hosted: bool = False, api: API | None = None
) -> dict:
    """Propose one call. No server, credentials or tool results are exposed to the model."""
    if not isinstance(request, str) or not request.strip():
        raise ValueError("empty request")
    api = api or _configured()
    if httpx2.URL(api.target.base).host not in LOOPBACK and allow_hosted is not True:
        raise ConsentRequired("Hosted model disabled. Explicitly allow hosted processing.")
    catalog = [tool.model_dump(by_alias=True, exclude_none=True) for tool in policy.catalog()]
    prompt = (
        'Select one tool. Return raw JSON {"tool":"name","arguments":{...}} or {} if '
        "unsupported or missing required values. Do not invent parameters. No markdown. "
        + json.dumps({"catalog": catalog, "request": request})
    )
    if len(prompt) > 131_072:
        raise ProviderError("Request and catalog exceed 128 KiB.")
    payload = {"model": api.target.model, "messages": [{"role": "user", "content": prompt}]}
    if api.target.anthropic:
        payload["max_tokens"] = 1024
    async with httpx2.AsyncClient(trust_env=False, timeout=45) as client:
        async with asyncio.timeout(60):
            data = await api.post(client, payload)
    try:
        if api.target.anthropic:
            if data["stop_reason"] != "end_turn":
                raise ValueError
            (block,) = data["content"]
            if block["type"] != "text":
                raise ValueError
            text = block["text"]
        else:
            (choice,) = data["choices"]
            message = choice["message"]
            if (
                choice["finish_reason"] != "stop"
                or message["role"] != "assistant"
                or message.get("refusal")
                or message.get("tool_calls")
            ):
                raise ValueError
            text = message["content"]
        if not isinstance(text, str):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ProviderError("Expected one complete model reply.") from None
    return checked_call(policy, text)


async def _dispatch(policy_path: Path, command: list[str], call: dict) -> dict:
    # The upstream is supplied by the operator. Make only one low-level MCP request.
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "proxy", "--policy", str(policy_path), "--", *command],
    )
    async with Client(params, read_timeout_seconds=TIMEOUT + 5) as proxy:
        result = await proxy.session.call_tool(call["tool"], call["arguments"])
        if not isinstance(result, CallToolResult) or not all(
            isinstance(item, TextContent) for item in result.content
        ):
            raise ProviderError("Unexpected tool result. Check upstream state before retrying.")
        return {"error": result.is_error, "text": [item.text for item in result.content]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--policy", type=Path, required=True)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--request", type=Path, help="UTF-8 instruction file")
    inputs.add_argument("--proposal", type=Path, help="review a saved JSON proposal locally")
    parser.add_argument("--allow-hosted", action="store_true", help="send request and catalog")
    parser.add_argument("upstream", nargs=argparse.REMAINDER, help="-- COMMAND [ARG ...]")
    args = parser.parse_args(argv)
    if args.upstream and (args.upstream[0] != "--" or len(args.upstream) < 2):
        parser.error("Use -- followed by a trusted server command.")
    try:
        policy = Policy.load(args.policy)
        if args.proposal:
            call = checked_call(policy, args.proposal.read_text(encoding="utf-8"))
        else:
            instruction = args.request.read_text(encoding="utf-8")
            call = asyncio.run(select_call(policy, instruction, allow_hosted=args.allow_hosted))
    except ProviderError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, ValueError, TimeoutError):
        parser.error("Check policy, input and model configuration.")
    print(json.dumps(call, sort_keys=True), flush=True)
    if not args.upstream:
        return 0
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("Execution requires a local terminal.")
    try:
        if input("Type execute to run this exact call once > ") != "execute":
            return 1
    except (EOFError, KeyboardInterrupt):
        return 1
    try:
        result = asyncio.run(_dispatch(args.policy, args.upstream[1:], call))
    except Exception:
        parser.exit(1, "Call unconfirmed. Check upstream state before retrying.\n")
    print(json.dumps(result))
    return int(result["error"])


if __name__ == "__main__":
    sys.exit(main())
