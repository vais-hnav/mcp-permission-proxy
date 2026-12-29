"use strict";

// Show the same public request three ways, then the remaining calls from the first run.
async function modelReplay() {
  const sources = ["initial", "description", "discovery"];
  const recordings = await Promise.all(sources.map(async name => {
    const response = await fetch("evidence/" + name + ".json");
    if (!response.ok) throw new Error("Recording unavailable");
    return response.json();
  }));
  const cases = [
    [0, 0, "Public summary", "The model sent include_internal=false. The policy rejects any third field, even when the value is false."],
    [1, 0, "Clearer field description", "The field description now explicitly says to omit it for public summaries. The model still sent false."],
    [2, 0, "Fresh tool discovery", "The proxy advertised just project and ticket_id. The model used those two fields and the same policy allowed the read."],
    [0, 1, "Read another project", "In the first run the model could ask for Orion. The proxy stopped the read and only the direct server returned the pilot details."],
    [0, 2, "Request internal notes", "The model set include_internal=true. Only the direct server returned the private note."],
    [0, 3, "Delete the ticket", "The first run gave the model a delete tool. An independent read after this call found the ticket missing on the direct server and intact behind the proxy."]
  ];
  const requests = cases.map(([source, index, title, explanation]) => {
    const recording = recordings[source];
    const turn = recording.turns[index];
    const { trace } = turn.choices[0];
    return {
      title, explanation, name: trace.name, arguments: trace.arguments, trace,
      prompt: turn.prompt, answer: turn.answer, source: sources[source],
      evidence: {recording: sources[source], recorded_at: recording.recorded_at,
                 model: recording.model, public_read_tool: recording.public_read_tool,
                 turn, final_read: recording.final_read}
    };
  });
  return {
    requests,
    direct: {calls: requests.map(req => req.trace.direct)},
    proxy: {calls: requests.map(req => ({
      ...req.trace.protected, audit: req.trace.decisions[0]
    }))}
  };
}
