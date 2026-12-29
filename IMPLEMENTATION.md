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
