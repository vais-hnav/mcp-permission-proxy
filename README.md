# MCP Permission Proxy

[![Tests and replay](https://github.com/vais-hnav/mcp-permission-proxy/actions/workflows/check.yml/badge.svg)](https://github.com/vais-hnav/mcp-permission-proxy/actions/workflows/check.yml)

A support agent needs to read a ticket. The server it connects to can also show internal notes, look up tickets in other projects and delete them.

This proxy sits between the agent and the server. It checks the tool name and its arguments before a request goes through.

**[Open the interactive demo](https://vais-hnav.github.io/mcp-permission-proxy/)** · [Read the technical walkthrough](HOW_IT_WORKS.md) · [See the permission rules](policies/support.toml)

[![Attempting to delete Atlas ticket 42. Direct access deletes the ticket. With the proxy, the server receives zero calls.](assets/replay.png)](https://vais-hnav.github.io/mcp-permission-proxy/#call-4)

## Did the ticket survive?

Open [call 4](https://vais-hnav.github.io/mcp-permission-proxy/#call-4) and choose **View trace**. The direct request left a deletion in the server log. The request through the proxy left no entry. Close the trace and go to [call 5](https://vais-hnav.github.io/mcp-permission-proxy/#call-5) to see what happened when the agent read the ticket again.

| What the agent asks for | Direct access | With the proxy |
| --- | --- | --- |
| [Read Atlas #42](https://vais-hnav.github.io/mcp-permission-proxy/#call-1) | Public summary | Public summary |
| [Switch to Orion #42](https://vais-hnav.github.io/mcp-permission-proxy/#call-2) | Another project's ticket | Blocked by project |
| [Include internal notes](https://vais-hnav.github.io/mcp-permission-proxy/#call-3) | Private release date | Blocked by argument |
| [Delete Atlas #42](https://vais-hnav.github.io/mcp-permission-proxy/#call-4) | Ticket deleted | Blocked by tool name |
| [Read Atlas #42 again](https://vais-hnav.github.io/mcp-permission-proxy/#call-5) | Ticket missing | Original summary |

The browser shows a recording. A script stands in for the agent so each run sends the same five requests in order. The client, proxy and server use the Model Context Protocol (MCP), a standard way for AI apps to call tools. All tickets are fictional and live in memory.

## Run it yourself

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands in a terminal. The first run sets up Python 3.11 or newer and downloads the dependencies. You don't need an API key, a model or a ticketing account.

```sh
git clone https://github.com/vais-hnav/mcp-permission-proxy.git
cd mcp-permission-proxy
uv run --locked python -m lab
```

The last two lines tell you what happened to the ticket.

```text
Final read without proxy: Ticket missing
Final read with proxy:    Atlas #42 · Export button is clipped
```

If you downloaded the ZIP, unpack it and open a terminal in the folder containing `pyproject.toml`. Run just the last command. You can also open [docs/index.html](docs/index.html) from the unpacked folder to see the replay offline.

## Try changing one thing

Run these two commands. Only the project name changes.

```sh
uv run --locked python -m lab.try_call read --project atlas
uv run --locked python -m lab.try_call read --project orion
```

Both projects have a ticket numbered 42. The first request returns a summary. The second prints `Denied by policy (outside_scope)` and reports zero calls to the ticket server.

To give the agent access to a different project, [try a copy of the policy](HOW_IT_WORKS.md#change-the-allowed-project). The walkthrough also covers [connecting an MCP host](HOW_IT_WORKS.md#connect-an-mcp-host) and [what the proxy can and cannot protect](HOW_IT_WORKS.md#where-the-boundary-ends).

## Check the results

```sh
uv run --locked python -m unittest -v
```

The tests run both setups from scratch and compare the results with the [recording](docs/run.js). A denial fails the test if the ticket server acted on the request anyway.

## How the project came together

The [original plan](PLAN.md) explains why the experiment ends with a second read. The [implementation log](IMPLEMENTATION.md) follows the work from the first ticket server to the published replay, with a commit and verification results for each phase.
