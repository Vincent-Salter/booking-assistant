// The demo page. Everything a visitor sees comes from web.py; this file only draws it.
// All text from the server is added with textContent, never as HTML, so nothing a model or visitor writes can run here.

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (id) => document.getElementById(id);

/* ================================================================ The chat */

const chat = $("chat");
const log = $("log");
const input = $("input");
const sendButton = $("send");
const statusBox = $("status");
const state = { session: null, ended: false, busy: false, confirm: null, messagesLeft: null };

async function api(path, body) {
  try {
    const r = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await r.json().catch(() => ({ type: "error", text: "The server sent something unexpected." }));
    return { ok: r.ok, status: r.status, data };
  } catch {
    return { ok: false, status: 0, data: { type: "error", text: "Couldn't reach the server. Check your connection and try again." } };
  }
}

function add(className, text) {
  const li = document.createElement("li");
  li.className = className;
  li.textContent = text;
  log.append(li);
  log.scrollTop = log.scrollHeight;
  return li;
}

// The hidden half of the conversation: what the model asked for, and what the code answered.
function addHood(line) {
  const li = add("msg msg--hood", line);
  if (line.startsWith("code answers")) li.classList.add("is-code");
  if (line.startsWith("code:")) li.classList.add("is-alarm");
}

// Replies from a model on a CPU can take a while, so show that something is happening, and for how long.
function showTyping() {
  const li = document.createElement("li");
  li.className = "typing";
  li.innerHTML = '<span class="typing__dots" aria-hidden="true"><i></i><i></i><i></i></span><span></span>';
  const label = li.lastChild;
  const began = Date.now();
  const tick = () => {
    const secs = Math.round((Date.now() - began) / 1000);
    label.textContent = `Thinking… ${secs}s` + (secs >= 8 ? " · it runs on a small server, so replies take about half a minute" : "");
  };
  tick();
  const timer = setInterval(tick, 1000);
  log.append(li);
  log.scrollTop = log.scrollHeight;
  return () => { clearInterval(timer); li.remove(); };
}

// "Please check": the booking summary. The visitor confirms it; the model never can.
function showConfirm(summary) {
  const li = document.createElement("li");
  li.className = "confirm";
  const title = document.createElement("p");
  title.className = "confirm__title";
  title.textContent = "Please check before anything is booked";
  const text = document.createElement("p");
  text.className = "confirm__summary";
  text.textContent = summary;
  const actions = document.createElement("div");
  actions.className = "confirm__actions";
  const yes = document.createElement("button");
  yes.className = "btn btn--small";
  yes.type = "button";
  yes.textContent = "Yes, book it";
  yes.addEventListener("click", () => send("yes"));
  const change = document.createElement("button");
  change.className = "btn btn--small btn--ghost";
  change.type = "button";
  change.textContent = "Change something";
  change.addEventListener("click", () => {
    input.placeholder = "Say what you'd like to change…";
    input.focus();
  });
  actions.append(yes, change);
  li.append(title, text, actions);
  log.append(li);
  log.scrollTop = log.scrollHeight;
  state.confirm = li;
  yes.focus();
}

function closeConfirm() {
  if (!state.confirm) return;
  state.confirm.classList.add("is-answered");
  state.confirm.querySelectorAll("button").forEach((b) => (b.disabled = true));
  state.confirm = null;
  input.placeholder = "Type a message";
}

function setBusy(busy) {
  state.busy = busy;
  sendButton.disabled = busy || state.ended;
  input.disabled = state.ended;
  document.querySelectorAll("#suggestions .chip").forEach((b) => (b.disabled = busy || state.ended));
}

// "2026-12-22" -> "Tuesday 22 December". Worked out from the numbers, so the visitor's time zone can't shift the day.
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
function niceDate(iso) {
  const [y, m, d] = String(iso).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${DAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]} ${d} ${MONTHS[m - 1]}`;
}

function showStatus(data) {
  if (typeof data.messages_left === "number") {
    state.messagesLeft = data.messages_left;
    $("count").textContent = `${data.messages_left} messages left in this conversation`;
  }
  statusBox.className = "chat__status";
  statusBox.hidden = true;
  if (data.booked) {
    const b = data.booked;
    statusBox.textContent = `Booked in the practice diary: ${niceDate(b.date)} at ${b.time}, reference ${b.ref}.`;
    statusBox.classList.add("is-booked");
    statusBox.hidden = false;
  }
  if (data.handed_over) {
    statusBox.textContent = data.stuck
      ? "The assistant got stuck, so the code handed this to the clinic team. In this demo nothing is sent to anyone."
      : "Handed to the clinic team. In this demo nothing is sent to anyone.";
    statusBox.classList.add("is-handed");
    statusBox.hidden = false;
  }
  if (data.ended) {
    state.ended = true;
    add("msg msg--note", "This conversation has ended. Press Start again to try something else.");
  }
}

async function startSession() {
  const { ok, data } = await api("/api/session");
  if (!ok) {
    add("msg msg--error", data.text);
    return false;
  }
  state.session = data.session;
  state.ended = false;
  $("fake-banner").hidden = !data.fake;
  showStatus(data);
  return true;
}

async function send(text) {
  text = text.trim();
  if (!text || state.busy || state.ended) return;
  setBusy(true);
  if (!state.session && !(await startSession())) return setBusy(false);
  closeConfirm();
  add("msg msg--you", text);
  input.value = "";
  const stopTyping = showTyping();
  let res = await api("/api/chat", { session: state.session, text });
  // The answer may take longer than one request is allowed to wait, so keep asking until it arrives.
  while (res.ok && res.data.type === "waiting") res = await api("/api/poll", { session: state.session });
  stopTyping();
  const data = res.data;
  if (!res.ok) {
    add("msg msg--error", data.text || "Something went wrong.");
    if (res.status === 410) state.session = null;     // ended on the server: the next message starts a new one
  } else {
    (data.lines || []).forEach(addHood);
    if (data.type === "reply") add("msg msg--bot", data.text);
    else if (data.type === "confirm") showConfirm(data.summary);
    else if (data.type === "busy" || data.type === "error") add("msg msg--error", data.text);
    showStatus(data);
  }
  setBusy(false);
  if (!state.confirm && !state.ended) input.focus();
}

$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  send(input.value);
});
// Enter sends; Shift+Enter starts a new line.
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    send(input.value);
  }
});
document.querySelectorAll("#suggestions .chip").forEach((chip) => chip.addEventListener("click", () => send(chip.textContent)));

$("hood").addEventListener("change", (e) => chat.classList.toggle("show-hood", e.target.checked));

$("restart").addEventListener("click", async () => {
  if (state.session) api("/api/end", { session: state.session });
  state.session = null;
  state.ended = false;
  state.confirm = null;
  log.replaceChildren(log.firstElementChild.cloneNode(true));   // keep only the greeting
  statusBox.hidden = true;
  $("count").textContent = "";
  input.placeholder = "For example: can I book lip filler next Thursday around 4pm?";
  setBusy(false);
  input.focus();
});

// Made-up details. 07700 900000 to 900999 are numbers Ofcom keeps for fiction, and example.com is reserved too.
const FIRST = ["Maya", "Sam", "Priya", "Tom", "Aisha", "Leo", "Grace", "Omar", "Ellie", "Jonah"];
const LAST = ["Osei", "Example", "Patel", "Hughes", "Rahman", "Fletcher", "Nowak", "Bennett", "Clarke", "Ross"];
$("example-details").addEventListener("click", () => {
  const pick = (list) => list[Math.floor(Math.random() * list.length)];
  const first = pick(FIRST);
  const last = pick(LAST);
  const number = String(Math.floor(Math.random() * 1000)).padStart(3, "0");
  const details = `${first} ${last}, ${first.toLowerCase()}.${last.toLowerCase()}@example.com, 07700 900${number}`;
  input.value = input.value.trim() ? `${input.value.trim()} ${details}` : details;
  input.focus();
});

/* ================================================================ The clinic's menu and hours */

fetch("/api/clinic")
  .then((r) => (r.ok ? r.json() : Promise.reject()))
  .then((info) => {
    $("clinic-name").textContent = info.name;
    const row = (left, right) => {
      const li = document.createElement("li");
      const a = document.createElement("span");
      const b = document.createElement("span");
      a.textContent = left;
      b.textContent = right;
      li.append(a, b);
      return li;
    };
    $("menu").replaceChildren(...info.treatments.map((t) => row(`${t.name} · ${t.mins} min`, t.price)));
    $("hours").replaceChildren(...info.hours.map((h) => row(h.day, h.open ? `${h.open}–${h.close}` : "Closed")));
  })
  .catch(() => $("menu").replaceChildren(Object.assign(document.createElement("li"), { textContent: "Couldn't load the treatments." })));

/* ================================================================ Results, from results.json */

fetch("results.json", { cache: "no-cache" })
  .then((r) => r.json())
  .then((results) => {
    const missing = "to be measured";
    const cell = (value, show) => {
      const td = document.createElement("td");
      const known = value !== null && value !== undefined;
      td.textContent = known ? show(value) : missing;
      if (!known) td.className = "is-missing";
      return td;
    };
    const rows = results.rows.map((r) => {
      const tr = document.createElement("tr");
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = r.model;
      tr.append(
        name,
        cell(r.passed !== null && r.of !== null ? [r.passed, r.of] : null, ([p, n]) => `${p} of ${n}`),
        cell(r.low !== null && r.high !== null ? [r.low, r.high] : null, ([lo, hi]) => `${Math.round(lo * 100)}% to ${Math.round(hi * 100)}%`),
        cell(r.seconds_per_reply, (s) => `${s} s`),
        cell(r.cost_per_conversation, (c) => String(c)),
      );
      return tr;
    });
    $("results-body").replaceChildren(...rows);
    $("results-note").textContent = results.note
      || "The likely range is a 95% Wilson interval: with few test cases, a score can't be pinned down closely.";
  })
  .catch(() => {
    $("results-body").innerHTML = '<tr><td colspan="5">Couldn\'t load the results.</td></tr>';
  });

/* ================================================================ Page touches, carried over from the Pivix site */

const revealed = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      const el = entry.target;
      el.classList.add("is-in");
      revealed.unobserve(el);
      const delay = Number(getComputedStyle(el).getPropertyValue("--i") || 0) * 90;
      setTimeout(() => el.classList.add("is-done"), 950 + delay);
    });
  },
  { rootMargin: "0px 0px -8% 0px", threshold: 0.08 },
);
document.querySelectorAll("[data-reveal]").forEach((el) => revealed.observe(el));

const nav = $("nav");
window.addEventListener("scroll", () => nav.classList.toggle("is-scrolled", window.scrollY > 24), { passive: true });

// The nav highlight slides to whichever section is on screen.
const links = [...document.querySelectorAll(".nav__links a")];
const pill = document.querySelector(".nav__pill");
const sections = links.map((a) => document.querySelector(a.getAttribute("href")));
let activeLink = null;
function movePill(link) {
  links.forEach((a) => a.setAttribute("aria-current", String(a === link)));
  if (!link) {
    pill.style.opacity = "0";
    return;
  }
  pill.style.opacity = "1";
  pill.style.width = `${link.offsetWidth}px`;
  pill.style.transform = `translateX(${link.offsetLeft}px)`;
}
function syncNav() {
  const line = window.innerHeight * 0.4;
  let current = null;
  sections.forEach((section, i) => {
    const rect = section.getBoundingClientRect();
    if (rect.top <= line && rect.bottom > line) current = links[i];
  });
  if (current !== activeLink) {
    activeLink = current;
    movePill(current);
  }
}
window.addEventListener("scroll", () => requestAnimationFrame(syncNav), { passive: true });

// Phones: the links open from a menu button, and close again when one is chosen.
const menuButton = $("nav-menu");
function setMenu(open) {
  nav.classList.toggle("is-open", open);
  menuButton.setAttribute("aria-expanded", String(open));
}
menuButton.addEventListener("click", () => setMenu(!nav.classList.contains("is-open")));
links.forEach((a) => a.addEventListener("click", () => setMenu(false)));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setMenu(false); });

// "Live" shows only when the server says the real model is up, never for the stand-in.
fetch("/api/health", { cache: "no-store" })
  .then((r) => r.json())
  .then((h) => { $("live").hidden = h.model_ok !== true; })
  .catch(() => {});
window.addEventListener("resize", () => movePill(activeLink));
syncNav();

if (!reduceMotion) {
  document.querySelectorAll(".card").forEach((card) => {
    card.addEventListener("pointermove", (e) => {
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${e.clientX - r.left}px`);
      card.style.setProperty("--my", `${e.clientY - r.top}px`);
    });
  });
}
