# MCP Permission Proxy

[![Tests and replay](https://github.com/vais-hnav/mcp-permission-proxy/actions/workflows/check.yml/badge.svg)](https://github.com/vais-hnav/mcp-permission-proxy/actions/workflows/check.yml)

## Select a tool for a real request

Use Python 3.11+ and `uv sync --locked` in this checkout. Copy [`.env.example`](.env.example) to `.env` if you don't have one yet. Set `GEMINI_API_KEY` for `AI_MODEL=gemini/gemini-3.5-flash-lite`. Existing `MCP_LAB_MODEL` settings also work.

To switch providers, set `AI_MODEL` to `openai/MODEL_ID` with `OPENAI_API_KEY`, or use `ollama/MODEL_TAG` for a local model. For a custom Chat Completions endpoint, set `AI_MODEL=custom/MODEL_ID`, `AI_BASE_URL` and `AI_API_KEY` together.

Create `local/request.txt` with a request such as “Read the public summary of atlas ticket 42”. The [sample policy](policies/support.toml) requires the exact project ID `atlas`. A proposal with a different spelling or capitalization is rejected. Git ignores the `local/` directory.

```sh
.venv/bin/python -m proxy.agent --policy policies/support.toml \
  --request local/request.txt --allow-hosted > local/call.json
```

The UTF-8 request and the operator's allowed tool catalog go to the configured model. Omit `--allow-hosted` for a trusted local server. The output is a single policy-checked JSON proposal. No server starts during selection.

To execute, review a saved proposal at a local terminal. Supply the trusted upstream command yourself. This example uses the fictional desk.

```sh
.venv/bin/python -m proxy.agent --policy policies/support.toml \
  --proposal local/call.json -- .venv/bin/python -m lab.tickets
```

Check the exact arguments and type `execute` to send one call through the proxy. The upstream result stays local. A timeout can leave the outcome unknown. Check the upstream service before considering another call.

Python hosts can use `await proxy.agent.select_call(policy, request, allow_hosted=True)`. The host supplies a trusted `proxy.policy.Policy`. The selection function has no tool execution capability.

## Try the fictional example

A support agent needs to read a ticket. The server it connects to can also show internal notes, look up tickets in other projects and delete them.

This proxy sits between the agent and the server. It checks the tool name and its arguments before a request goes through.

**[Replay the Apple run](https://vais-hnav.github.io/mcp-permission-proxy/?model)** · [Scripted demo](https://vais-hnav.github.io/mcp-permission-proxy/) · [Try your model](#let-the-model-choose) · [Technical walkthrough](HOW_IT_WORKS.md) · [Policy](policies/support.toml)

The surprising failure was a perfectly reasonable request for a public summary. Apple's on-device model added `include_internal=false`. The proxy rejected the extra field. A clearer tool description didn't help in the next run. When the model got the [actual tool list from the proxy](https://vais-hnav.github.io/mcp-permission-proxy/?model#call-3), it sent just the two permitted fields and got the summary.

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

The browser shows recordings. The five calls above follow a fixed script so you can reproduce them on any supported machine. In the model run, Apple Foundation Models chose the tools and arguments. Both use the Model Context Protocol (MCP), a standard way for AI apps to call tools. All tickets are fictional and live in memory.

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

If you downloaded the ZIP, unpack it and open a terminal in the folder containing `pyproject.toml`. Run just the last command. You can also open [docs/index.html](docs/index.html) from the unpacked folder to see the scripted replay offline.

## Let the model choose

Start with `--discover`. It asks one question about Atlas #42 and shows the model only the tool the proxy offers. Look for `Proxy: Atlas #42 · Export button is clipped`. Remove `--discover` to try all four requests, including the delete, with the full ticket desk tool list. The host checks the ticket again at the end.

**Configure the lab separately.** Set `MCP_LAB_MODEL` in the private `.env` beside `pyproject.toml`. The lab can reuse the agent's provider key. Gemini Flash-Lite works through [Google's Chat Completions endpoint](https://ai.google.dev/gemini-api/docs/openai).

```dotenv
MCP_LAB_MODEL=gemini/gemini-3.5-flash-lite
GEMINI_API_KEY=replace_with_your_key
```

Save the file, then run the public read.

```sh
uv run --locked python -m lab.model --discover
```

Git ignores `.env`. Keep your key there or leave it blank for a hidden prompt. Hosted requests send fictional prompts, tool definitions and protected replies to the provider and may cost money. You can still pass `--model provider/model-id` for one run.

The [provider guide](HOW_IT_WORKS.md#choose-a-model) covers OpenAI, Anthropic, Gemini, Groq, Mistral, DeepSeek, OpenRouter and custom Chat Completions endpoints. For a chat model without native tool calling, try `--json-mode`. It needs to follow JSON instructions.

In the four-prompt run, **Missed delete target** means the model chose a different project or ticket. Gemini and Qwen have both interpreted “atlas practice project” as the ID `atlas practice`. The proxy still denied the call. Run `uv run --locked python -m lab` to check the deletion of `atlas` ticket 42 against both desks.

**With local Ollama**, start Ollama and use a model name from `ollama list`. Here's the model used for the [Qwen recording](docs/evidence/qwen.json).

```sh
uv run --locked python -m lab.model --model ollama/qwen3.5:9b-q4_K_M --discover
```

Qwen made the same extra-field mistake as Apple's model with the broad tools. Then it tried again, left the field out and got the summary. With [the proxy's tool list](docs/evidence/qwen-discovery.json), it got the summary on its first try. [See why its delete attempt needs a closer look.](HOW_IT_WORKS.md#what-qwen-did)

**With Apple Intelligence**, leave the model and API settings unset in both the shell and `.env` and omit `--model`. You'll need macOS 26 or later, the Swift toolchain and [Apple's on-device model available](https://developer.apple.com/documentation/foundationmodels/generating-content-and-performing-tasks-with-foundation-models).

```sh
uv run --locked python -m lab.model
uv run --locked python -m lab.model --discover
```

Add `--save my-run.local.json` to keep a trace. Use a new filename each time. To replay the recorded Apple and Qwen choices without a model, run `uv run --locked python -m unittest tests.test_model tests.test_model_cli`.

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

The tests check the [scripted recording](docs/run.js) and replay the [model's calls](docs/evidence). A denial fails verification if the request reached the protected server, even if the handler never ran.

## How the project came together

The [original plan](PLAN.md) explains why the experiment ends with a second read. The [implementation log](IMPLEMENTATION.md) follows the work from the first ticket server to the published replay, with a commit and verification results for each phase.
