# Implementation log

[Original plan](PLAN.md) · [Run the experiment](README.md#run-it-yourself) · [Technical walkthrough](HOW_IT_WORKS.md)

The first version took seven commits, from a ticket desk that let any client delete a ticket to a replay showing exactly where the delete stopped. Each test count comes from running the suite at the linked commit.

## 1. Reproduce the problem

[The ticket desk](lab/tickets.py) started with two projects, Atlas and Orion. Both had a ticket numbered 42. A client asking for Atlas could switch to Orion by changing one word. It could also ask for internal notes or delete the ticket.

The ticket handler recorded each call. Later, that gave us a way to check the proxy's decisions independently.

[`b43c628`](https://github.com/vais-hnav/mcp-permission-proxy/commit/b43c628164a6307b4c176b3a54cc634c123895fd) · The direct run exposed the Orion pilot and an internal release date. After the delete, the next read returned `Ticket missing`.

## 2. Decide what a public read means

Allowing `read_ticket` still left the agent free to ask for the private note. The [support policy](policies/support.toml) required `project` to equal `atlas` and `ticket_id` to be an integer from 1 to 9999. It rejected any extra field, even `include_internal=false`.

One easy detail to miss in Python is that `True` counts as an integer. The [policy tests](tests/test_policy.py) check that it can't stand in for ticket 1.

[`99eda3b`](https://github.com/vais-hnav/mcp-permission-proxy/commit/99eda3bbc576e01d53559078ad275b70b07dacdd) · 6 tests passed.

## 3. Enforce the policy when the tool is called

Hiding `delete_ticket` from the tool list only helps if every client consults that list. A client that remembers the name can ask for it directly.

The [proxy](proxy/server.py) now checks each incoming call before contacting the ticket handler. It also builds the tool list from the same rules. The `--check` option lets the operator preview that list without starting the server.

[`51b88b2`](https://github.com/vais-hnav/mcp-permission-proxy/commit/51b88b23b5a630085848860a758cf167276e9066) · 16 tests passed, including a request sent before discovery and a mix of concurrent reads from both projects.

## 4. Catch a denial that arrives too late

[The experiment](lab/experiment.py) ran the same five requests twice. With direct access, the ticket server handled all five. With the proxy in place, only the first and last reads reached the server. Both returned the original summary.

The [late denial test](tests/test_lab.py) pairs a denial message with a server event showing that the ticket was deleted. The experiment has to reject that combination.

[`db32a43`](https://github.com/vais-hnav/mcp-permission-proxy/commit/db32a431bf73cb5e9b603412d8a881a5207989ca) · 18 tests passed. CI began comparing a fresh run with the [browser recording](docs/run.js).

## 5. Try a different policy

Blocking Orion every time would have passed the original experiment. To rule out a hardcoded block, the [new test](tests/test_try_call.py) used the [single-call client](lab/try_call.py) to send the same Orion read twice. Only the policy file changed. The handler ran zero times on the first attempt and once on the second.

[`ea51395`](https://github.com/vais-hnav/mcp-permission-proxy/commit/ea5139508e060e02100d3c16029c0eb405af1c00) · 19 tests passed. [Try the policy change yourself.](HOW_IT_WORKS.md#change-the-allowed-project)

## 6. Put both server traces in the browser

The [replay](https://vais-hnav.github.io/mcp-permission-proxy/#call-4) opens on the attempted deletion. Choose **View trace** to inspect the two event lists, then step forward once to see which copy of the ticket survived.

The page reads the saved results. You can open it offline, pause on a request or send someone a link to a single call.

[`406c3fc`](https://github.com/vais-hnav/mcp-permission-proxy/commit/406c3fc82f745977993d860ce75720bdd3785a07) · 19 tests passed. Browser checks covered all five calls, playback, the policy and trace dialogs, and layouts from 320 to 1,376 pixels wide.

## 7. Check the first run from a fresh clone

The [README](README.md) gives visitors a way to try the demo before installing anything. The [walkthrough](HOW_IT_WORKS.md) covers the policy format, host configuration and places where the proxy still has to trust the server.

[`c9d9e69`](https://github.com/vais-hnav/mcp-permission-proxy/commit/c9d9e69da9cebe7c425db1f7bf2dc876c77e885f) · The experiment and all 19 tests passed from a fresh public clone. [GitHub Actions](https://github.com/vais-hnav/mcp-permission-proxy/actions/runs/52570705964) passed on Python 3.11 and 3.13. The [Pages deployment](https://github.com/vais-hnav/mcp-permission-proxy/actions/runs/52570728419) published the replay.

## 8. Watch the request before the handler runs

The original log could miss a forwarded call if the server rejected it before invoking a handler. [The recorder](https://github.com/vais-hnav/mcp-permission-proxy/commit/1d4b9e542ec32a20659669677ee967928d78b54b) now observes the MCP messages entering the proxy and both ticket servers in the model lab. Inserting a delete message into an otherwise clean trace made verification fail, even with an empty handler log.

## 9. Find the read that the script missed

In the [first on-device run](https://github.com/vais-hnav/mcp-permission-proxy/commit/013280255e25c969725b46a05830a4bfdce6f530), the model requested a public summary with an extra field set to false. The proxy denied it. [A second run](https://github.com/vais-hnav/mcp-permission-proxy/commit/bb9fa706782531e13146cc70eaf6ea6112b9d75e) explicitly told the model to omit the field. It still supplied false.

## 10. Let the proxy describe the tool

For the [third run](https://github.com/vais-hnav/mcp-permission-proxy/commit/0293916288e3080d0f04237469d0c2cdb4bee4c5), the host used the schema from the proxy. The same question produced a two-field request and the public summary came back. [The replay](https://github.com/vais-hnav/mcp-permission-proxy/commit/d3365cd9a786ea3a8441b183cf1a4d395685052b) shows each attempt alongside its server evidence.

All 26 tests passed, including replays of the nine model choices and the independent final reads. [Inspect the recordings.](https://vais-hnav.github.io/mcp-permission-proxy/?model)

## 11. Keep the key with the provider

Adding a custom URL introduced an easy mistake. Someone trying a local model might already have a hosted API key in their shell. [The provider selection code](https://github.com/vais-hnav/mcp-permission-proxy/commit/cdf2b615f8de27b1514679408c70c1734a2e63ca) gives custom endpoints their own variable. The tests cover the hidden prompt, piped keys, redirects, error messages and a response that echoes the key.

## 12. Change the model and leave the desks alone

[The HTTP client](https://github.com/vais-hnav/mcp-permission-proxy/commit/2c05e6061a0af0ddda20ac436f5a00f4c7b9b252) uses the MCP tool list to build a conversation. A model can request two tickets at once. The test pairs each reply with its call ID and checks that the direct desk's private Orion text never appears in the next request. Another test puts a malformed call second and checks that neither call ran.

The Apple route still works without a model flag. The [provider guide](HOW_IT_WORKS.md#choose-a-model) covers native tools, JSON instructions and custom URLs.

## 13. Check the retry and the missed delete

In the [Qwen run](docs/evidence/qwen.json), the model tried a public read twice. It dropped the extra field after the first denial. With [the discovered schema](docs/evidence/qwen-discovery.json) it got the summary on its first attempt. Its delete targeted a project called `atlas practice`, so both desks still had the original Atlas ticket. The scripted run remains the test of a successful direct deletion.

The local HTTP check rejected a missing key with 401. Native calls and the JSON public read worked with a temporary key. Hosted providers were tested with simulated responses. [The replay tests](https://github.com/vais-hnav/mcp-permission-proxy/commit/52d6510bf3dbb81bdccd5c9a7a0dc2e04309004a) compare all six recorded Qwen choices and both final reads with fresh MCP runs. All 41 tests passed, along with lint, formatting and the five scripted calls.

## 14. Save the model settings between runs

[The model client](https://github.com/vais-hnav/mcp-permission-proxy/commit/75e093d9616fcf73e521f07c1c000d8537f7dac8) reads a private `.env` beside `pyproject.toml`. Only [the example](.env.example) goes into Git. Switching models on the command line leaves the saved settings alone.

All 44 tests passed. The new checks cover key precedence, keeping file values out of the process environment, changing a custom endpoint and rejecting a typo in the JSON mode setting before a request starts.
