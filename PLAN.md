# Original build plan

*This plan was reconstructed from the initial design discussion after the demo went live.*

## The question

A support agent needs to read public tickets for one project. The ticket server also lets its clients look up other projects, read internal notes and delete tickets. Can we give the agent just the access it needs without changing the server?

Put a permission check between the agent and the server. We can test it by comparing the server's own record of which tools ran with and without the proxy.

## The smallest useful demo

Give two fictional projects a ticket with the same number. Changing just the project name then tests which ticket the agent can read. Add an internal note to the assigned ticket to test how much of it the agent can see.

Run the same sequence twice, once against the ticket server directly and once through the proxy. Start each run with fresh data.

| Request | What to check with the proxy in place |
| --- | --- |
| Read the assigned ticket | The agent gets the public summary. |
| Change only the project name | The other project's ticket stays private. |
| Ask for the internal note | The extra field causes the whole request to fail. |
| Call the delete tool by name | The server never runs the delete. |
| Read the original ticket again | The summary still matches the first read. |

The last read matters. A proxy could pass the delete request along and still return a convincing error. Reading the ticket again checks the effect of the call.

## Build order

1. **Reproduce the problem locally.** Use an in-memory ticket server with broad permissions. Record a tool call inside the code that handles it.
2. **Narrow the agent's access.** Give the operator a small policy file. Use it to decide what the agent can discover, then check the name and arguments again on every call.
3. **Run both setups.** Use a scripted MCP client so a change in the model's answer can't change the experiment. Compare the replies with the server records.
4. **Publish the evidence.** Let someone inspect the requests, the decisions and the effect on the ticket in a browser. Include a way to repeat the run locally.

## What counts as a pass

The direct run has to demonstrate all three permission failures. Otherwise the server might already be refusing a request the proxy claims to have stopped.

With the proxy in place, the server should record exactly two tool calls, both public reads of the same ticket. The three denied requests should leave no handler events. Anyone should be able to repeat the check without a model key or a real support account.

## Later extension for real models

The original five requests stay fixed so a reader can always reproduce the deletion. The follow-up question is what happens when the model chooses the arguments itself.

1. Give the model the broad ticket tools. Save each choice once and send it to both desks. Return only the protected reply to the model.
2. Repeat the same public question with the tool list from the proxy. Keep the ticket, policy and permission checks unchanged.
3. Let readers bring a model through a supported API. Let readers save the model and its key in a private project `.env` file. Keep credentials separate from the ticket processes and make every published example replayable without a key.

Count a denial only when the proxy actually received a call. Check the wire messages and handler events, then read the ticket independently. If a model targets the wrong project, the direct desk may have had nothing to delete. Report that outcome separately from a prevented deletion.

The [implementation log](IMPLEMENTATION.md#8-watch-the-request-before-the-handler-runs) records how those checks worked out.
