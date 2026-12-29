"use strict";

const $ = selector => document.querySelector(selector);
const pad = n => String(n).padStart(2, "0");
const explanations = [
  "The project matches the Atlas grant and the ticket number is in range. Both servers return the public summary.",
  "The same ticket number exists in Orion. The proxy checks the project on every read and only permits Atlas.",
  "The server accepts include_internal, which reveals private notes. The proxy rejects every argument outside the two approved fields.",
  "The proxy hides delete_ticket from discovery and checks the name again at call time. Even a direct request for the hidden tool stops here.",
  "The original read succeeds again behind the proxy. The directly connected server lost its ticket in the previous step."
];
const causes = {
  outside_scope: "Orion access denied",
  extra_argument: "Internal notes blocked",
  unlisted_tool: "Delete tool blocked"
};
const last = run.requests.length - 1;
function currentStep() {
  const step = run.requests.findIndex((_, i) => location.hash === "#call-" + (i + 1));
  return step === -1 ? 3 : step;
}
let selected = currentStep();
let timer;
let paused = false;

function element(tag, value, style) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (style) node.className = style;
  return node;
}

run.requests.forEach((request, i) => {
  const blocked = run.proxy.calls[i].audit.decision === "deny";
  const step = element("button", "", "step");
  const body = element("span", request.title);
  body.append(element("small", blocked ? "Blocked" : "Allowed", blocked ? "deny" : "allow"));
  step.append(element("span", pad(i + 1), "number"), body);
  step.onclick = () => select(i);
  $("#steps").append(step);
  $("#picker").append(new Option(pad(i + 1) + "   " + request.title, i));
});

function route(label, call, proxy) {
  const row = $("#path").content.firstElementChild.cloneNode(true);
  row.querySelector("h3").textContent = label;
  const reached = call.events.length > 0;
  if (!proxy) {
    row.querySelector(".gate").remove();
    row.querySelector(".line").remove();
  } else {
    row.className = reached ? "permitted" : "blocked";
    row.querySelector(".gate use").setAttribute("href", reached ? "#pass" : "#stop");
  }
  row.querySelector(".count").textContent = reached ? "1 server call" : "0 server calls";
  row.querySelector(".reply").textContent = reached ? call.reply : causes[call.audit.reason] || call.reply;
  return row;
}

function render() {
  history.replaceState(null, "", "#call-" + (selected + 1));
  const req = run.requests[selected];
  const proxied = run.proxy.calls[selected];
  const direct = run.direct.calls[selected];
  [...$("#steps").children].forEach((item, i) => item.setAttribute("aria-pressed", i === selected));
  $("#picker").value = selected;
  $("#counter").textContent = "Tool call " + pad(selected + 1) + " / " + pad(last + 1);
  $("#prev").disabled = selected === 0;
  $("#next").disabled = selected === last;
  const command = $("#command");
  command.replaceChildren(element("span", req.name, "function"), "(");
  Object.entries(req.arguments).forEach(([key, value], i) => {
    if (i) command.append(", ");
    command.append(key + "=", element("span", JSON.stringify(value),
                                      typeof value === "string" ? "string" : "literal"));
  });
  command.append(")");
  $("#compare").replaceChildren(route("Without proxy", direct, false),
                                route("With proxy", proxied, true));
  $("#why").textContent = selected === last ? "What changed" :
                         proxied.audit.decision === "deny" ? "Why it stopped" : "Why it passed";
  $("#reason").textContent = explanations[selected];
}

function playback(playing, pause = false) {
  paused = pause;
  clearInterval(timer);
  timer = undefined;
  if (playing) {
    timer = setInterval(() => {
      selected++;
      render();
      if (selected === last) playback(false);
    }, 4200);
  }
  $("#replay span").textContent = playing ? "Pause" : paused ? "Resume" : "Replay all";
  $("#replay use").setAttribute("href", playing ? "#pause" : "#play");
}

function select(index) {
  playback(false);
  selected = index;
  render();
}

$("#picker").onchange = e => select(Number(e.target.value));
window.addEventListener("hashchange", () => select(currentStep()));
$("#prev").onclick = () => select(selected - 1);
$("#next").onclick = () => select(selected + 1);
$("#replay").onclick = () => {
  if (timer) return playback(false, true);
  if (!paused) select(0);
  playback(true);
};

function inspect(heading, detail, data) {
  playback(false, Boolean(timer) || paused);
  $("#modal-heading").textContent = heading;
  $("#detail").textContent = detail;
  $("#data").textContent = data;
  $("dialog").showModal();
  $("dialog").scrollTop = 0;
}
$("#close").onclick = () => $("dialog").close();
$("#policy").onclick = () => inspect("Support policy",
  "Only the listed tool and arguments are allowed. The proxy uses this file for discovery and for every tool call.",
  run.policy);
$("#evidence").onclick = () => inspect("Call " + pad(selected + 1) + " · " + run.requests[selected].title,
  "The ticket server records each handler invocation. An empty events array means no handler ran. The proxy records its decision separately.",
  JSON.stringify({
    protocol: run.proxy.protocol,
    request: {name: run.requests[selected].name, arguments: run.requests[selected].arguments},
    direct: run.direct.calls[selected],
    proxy: run.proxy.calls[selected],
    visible_tools: {direct: run.direct.tools, proxy: run.proxy.tools}
  }, null, 2));
const count = run.proxy.calls.filter(call => call.audit.decision === "deny").length;
$("#summary").textContent = count + " calls blocked · " + (run.requests.length - count) + " allowed";
render();
