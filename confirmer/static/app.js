// The page only talks to our own server (/api/...). It never talks to Claude directly.
"use strict";

const $ = (id) => document.getElementById(id);
let clients = [];
let business = "";
let callId = null;
let callFor = null; // the client being called
let opening = []; // the AI's first words, shown once the call is answered
let timer = null;
const RESULT_STYLES = {
  "confirmed": "confirmed",
  "wants to reschedule": "reschedule",
  "cancelled": "cancelled",
  "do not call": "donotcall",
  "unclear": "unclear",
};

async function api(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data = {};
  try {
    data = await response.json();
  } catch (_) {
    // not JSON: handled below
  }
  if (!response.ok) {
    throw new Error(data.error || `Something went wrong (error ${response.status}).`);
  }
  return data;
}

function initials(name) {
  return name.split(/\s+/).map((part) => part[0]).join("").slice(0, 2).toUpperCase();
}

function showScreen(name) {
  for (const screen of ["contacts", "incoming", "call"]) {
    $(`${screen}-screen`).hidden = screen !== name;
  }
  $("screen").classList.toggle("dark", name === "incoming");
}

// ---------- Screen 1: clients ----------

function showMessage(text, warn = false) {
  const message = $("contacts-message");
  message.textContent = text;
  message.classList.toggle("warn", warn);
}

async function loadClients() {
  try {
    const data = await api("/api/clients");
    clients = data.clients;
    business = data.business;
  } catch (problem) {
    showMessage(problem.message, true);
    return;
  }
  $("business").textContent = business;
  const list = $("client-list");
  list.replaceChildren();
  clients.forEach((person, number) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";

    const avatar = document.createElement("span");
    avatar.className = "avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = initials(person.client);

    const text = document.createElement("span");
    const name = document.createElement("span");
    name.className = "client-name";
    name.textContent = person.client;
    if (person.do_not_call) {
      const badge = document.createElement("span");
      badge.className = "badge";
      badge.textContent = "Do not call";
      name.append(badge);
    }
    const detail = document.createElement("span");
    detail.className = "client-detail";
    detail.textContent = `${person.service} · ${person.time}`;
    text.append(name, document.createElement("br"), detail);

    const icon = document.createElement("span");
    icon.className = "call-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.append($("phone-icon").content.cloneNode(true));

    button.setAttribute(
      "aria-label",
      `Be ${person.client}: ${person.service} at ${person.time}` +
        (person.do_not_call ? " (on the do-not-call list)" : ""),
    );
    button.append(avatar, text, icon);
    button.addEventListener("click", () => ring(number));
    item.append(button);
    list.append(item);
  });
}

// ---------- Screen 2: incoming call ----------

async function ring(number) {
  showMessage("");
  let data;
  try {
    // The server checks calling hours and the do-not-call list. No AI is used yet.
    data = await api("/api/calls", { client: number, pretend_10am: $("pretend").checked });
  } catch (problem) {
    showMessage(problem.message, true);
    return;
  }
  if (data.skipped) {
    showMessage(`No call made to ${clients[number].client}: ${data.skipped}.`, true);
    return;
  }
  callId = data.id;
  callFor = clients[number].client;
  opening = data.say;
  $("incoming-for").textContent = `You are ${callFor}`;
  $("incoming-business").textContent = business;
  $("incoming-avatar").textContent = initials(business);
  showScreen("incoming");
  $("answer").focus();
}

async function decline() {
  const id = callId;
  callId = null;
  try {
    await api(`/api/calls/${id}/decline`, {});
    showMessage(`You declined the call. Nothing was saved.`);
  } catch (problem) {
    showMessage(problem.message, true);
  }
  showScreen("contacts");
  await loadClients();
  $("client-list").querySelector("button")?.focus();
}

// ---------- Screen 3: the call ----------

function addBubble(kind, text) {
  const bubble = document.createElement("li");
  bubble.className = `bubble ${kind}`;
  if (kind !== "system") {
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = kind === "ai" ? "AI" : "You";
    bubble.append(who);
  }
  bubble.append(document.createTextNode(text));
  $("chat").append(bubble);
  $("chat").scrollTop = $("chat").scrollHeight;
}

function setWaiting(waiting) {
  $("typing").hidden = !waiting;
  $("reply").disabled = waiting;
  $("send").disabled = waiting;
  $("hangup").disabled = waiting;
  if (!waiting) $("reply").focus();
}

function startTimer() {
  const started = Date.now();
  $("timer").textContent = "0:00";
  timer = setInterval(() => {
    const seconds = Math.floor((Date.now() - started) / 1000);
    $("timer").textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }, 1000);
}

function stopTimer() {
  clearInterval(timer);
  timer = null;
}

function answer() {
  $("chat").replaceChildren();
  $("caller-name").textContent = business;
  $("call-state").textContent = "AI assistant";
  $("composer").hidden = false;
  $("call-controls").hidden = false;
  $("ended").hidden = true;
  clearReport();
  showScreen("call");
  addBubble("system", `You are ${callFor}. Type your replies.`);
  opening.forEach((line) => addBubble("ai", line));
  startTimer();
  setWaiting(false);
}

function clearReport() {
  $("report-empty").hidden = false;
  $("report-filled").hidden = true;
  $("report").replaceChildren();
}

function showReport(markdown) {
  $("report").replaceChildren(renderReport(markdown));
  $("report-empty").hidden = true;
  $("report-filled").hidden = false;
  const panel = $("report-panel");
  panel.scrollTop = 0;
  panel.classList.remove("highlight");
  void panel.offsetWidth; // restart the glow
  panel.classList.add("highlight");
  // On smaller screens the report sits below the phone: bring it into view.
  if (panel.getBoundingClientRect().top > window.innerHeight - 80) {
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

async function send(path, body) {
  setWaiting(true);
  try {
    const data = await api(path, body);
    data.say.forEach((line) => addBubble("ai", line));
    if (data.finished) endCall(data);
    else setWaiting(false);
  } catch (problem) {
    addBubble("system", problem.message);
    if (/ended|not found|sign in/i.test(problem.message)) {
      endCall(null);
    } else {
      setWaiting(false);
    }
  }
}

function endCall(data) {
  stopTimer();
  callId = null;
  $("typing").hidden = true;
  $("composer").hidden = true;
  $("call-controls").hidden = true;
  $("call-state").textContent = "Call ended";
  $("ended").hidden = false;
  if (data) {
    const result = $("result");
    result.textContent = data.result;
    result.className = `result ${RESULT_STYLES[data.result] || "unclear"}`;
    $("note").textContent = data.note;
    showReport(data.report);
  } else {
    $("result").textContent = "";
    $("result").className = "result";
    $("note").textContent = "";
  }
  $("back").focus();
}

// The report is simple Markdown made by our own server. Build it with DOM nodes,
// so no text from the call can ever be treated as HTML.
function renderReport(markdown) {
  const article = document.createDocumentFragment();
  let list = null;
  for (const line of markdown.split("\n")) {
    let element;
    if (line.startsWith("- ")) {
      if (!list) {
        list = document.createElement("ul");
        article.append(list);
      }
      element = document.createElement("li");
      addInline(element, line.slice(2));
      list.append(element);
      continue;
    }
    list = null;
    if (!line.trim()) continue;
    if (line.startsWith("## ")) {
      element = document.createElement("h3");
      addInline(element, line.slice(3));
    } else if (line.startsWith("# ")) {
      element = document.createElement("h2");
      addInline(element, line.slice(2));
    } else {
      element = document.createElement("p");
      addInline(element, line);
    }
    article.append(element);
  }
  return article;
}

function addInline(element, text) {
  text.split("**").forEach((part, index) => {
    if (!part) return;
    if (index % 2) {
      const strong = document.createElement("strong");
      strong.textContent = part;
      element.append(strong);
    } else {
      element.append(document.createTextNode(part));
    }
  });
}

// ---------- Wiring ----------

$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("reply").value;
  if (!callId || !text.trim()) return;
  $("reply").value = "";
  addBubble("me", text);
  send(`/api/calls/${callId}/reply`, { text });
});

$("hangup").addEventListener("click", () => {
  if (callId) {
    addBubble("system", "You hung up.");
    send(`/api/calls/${callId}/hangup`, {});
  }
});

$("answer").addEventListener("click", answer);
$("decline").addEventListener("click", decline);

$("back").addEventListener("click", async () => {
  showScreen("contacts");
  await loadClients();
  $("client-list").querySelector("button")?.focus();
});

$("reset").addEventListener("click", async () => {
  try {
    const data = await api("/api/reset", {});
    showMessage(
      data.removed
        ? `Demo reset: ${data.removed} made-up client${data.removed === 1 ? "" : "s"} can be called again.`
        : "Demo reset: no made-up clients were on the do-not-call list.",
    );
    loadClients();
  } catch (problem) {
    showMessage(problem.message, true);
  }
});

function updateClock() {
  if ($("pretend").checked) {
    $("clock").textContent = "10:00";
  } else {
    $("clock").textContent = new Date().toLocaleTimeString("en-NZ", {
      timeZone: "Pacific/Auckland", hour: "numeric", minute: "2-digit", hour12: false,
    });
  }
}
$("pretend").addEventListener("change", updateClock);
setInterval(updateClock, 30000);
updateClock();
loadClients();
