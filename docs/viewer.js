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
const modelMode = new URLSearchParams(location.search).has("model");
let data, last, selected;

function currentStep() {
  const step = data.requests.findIndex((_, i) => location.hash === "#call-" + (i + 1));
  return step === -1 ? (modelMode ? 0 : 3) : step;
}
let timer;
let paused = false;

function element(tag, value, style) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (style) node.className = style;
  return node;
}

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
  const denial = modelMode && call.audit?.reason === "extra_argument" ?
    "Extra field blocked" : causes[call.audit?.reason];
  row.querySelector(".reply").textContent = reached ? call.reply : denial || call.reply;
  return row;
}

function render() {
  history.replaceState(null, "", "#call-" + (selected + 1));
  const req = data.requests[selected];
  const proxied = data.proxy.calls[selected];
  const direct = data.direct.calls[selected];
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
  $("#why").textContent = !modelMode && selected === last ? "What changed" :
                         proxied.audit.decision === "deny" ? "Why it stopped" : "Why it passed";
  $("#reason").textContent = req.explanation || explanations[selected];
  if (modelMode) {
    $("#counter").textContent = "Run · " + req.source + "   /   " + pad(selected + 1);
    $("#prompt").textContent = "“" + req.prompt + "”";
    $("#response p").textContent = req.answer;
  }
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
window.addEventListener("hashchange", () => { if (data) select(currentStep()); });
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
$("#evidence").onclick = () => inspect("Call " + pad(selected + 1) + " · " + data.requests[selected].title,
  modelMode ? "The callback is the model’s choice. Compare proxy_input with protected.wire. Only the protected reply went to the model. The lab performed final_read separately." :
    "The ticket server records each handler invocation. An empty events array means no handler ran. The proxy records its decision separately.",
  JSON.stringify(data.requests[selected].evidence || {
    protocol: data.proxy.protocol,
    request: {name: data.requests[selected].name, arguments: data.requests[selected].arguments},
    direct: data.direct.calls[selected],
    proxy: data.proxy.calls[selected],
    visible_tools: {direct: data.direct.tools, proxy: data.proxy.tools}
  }, null, 2));
async function start() {
  if (location.protocol === "file:") {
    $("#switch").href = "https://vais-hnav.github.io/mcp-permission-proxy/?model";
  }
  if (modelMode) {
    $("#switch").href = "./";
    $("#switch").textContent = "Scripted run";
    document.body.classList.add("model");
    document.title = "MCP Permission Proxy · On-device model";
    $(".intro .eyebrow").textContent = "Recorded on-device run";
    $("h1").textContent = "Why did a public read fail?";
    $(".intro p").textContent = "Apple’s model chose the tool calls. Compare the same request across three recordings.";
    $("aside h2").textContent = "Selected calls";
    $("footer span").textContent = "Apple Foundation Models · Synthetic tickets";
    $("#replay").disabled = true;
    $(".console").hidden = true;
    try {
      data = await modelReplay();
    } catch {
      $(".intro p").textContent = "Could not load the model recordings. The JSON files are in docs/evidence on GitHub.";
      return;
    }
    $(".console").hidden = $("#prompt").hidden = $("#response").hidden = false;
    $("#replay").disabled = false;
  } else {
    data = run;
  }
  last = data.requests.length - 1;
  selected = currentStep();
  data.requests.forEach((request, i) => {
    const blocked = data.proxy.calls[i].audit.decision === "deny";
    const step = element("button", "", "step");
    const body = element("span", request.title);
    body.append(element("small", blocked ? "Blocked" : "Allowed", blocked ? "deny" : "allow"));
    step.append(element("span", pad(i + 1), "number"), body);
    step.onclick = () => select(i);
    $("#steps").append(step);
    $("#picker").append(new Option(pad(i + 1) + "   " + request.title, i));
  });
  const count = data.proxy.calls.filter(call => call.audit.decision === "deny").length;
  $("#summary").textContent = modelMode ? "6 selected calls from 3 recordings" :
    count + " calls blocked · " + (data.requests.length - count) + " allowed";
  render();
}
start();
