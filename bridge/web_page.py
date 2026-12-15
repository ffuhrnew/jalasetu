"""The one page of the web interface. It is plain HTML with one script that asks
/api/status every few seconds. Everything that comes from the network (names,
texts) is put into the page as text, never as markup."""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jalasetu</title>
<style>
:root { --bg:#f4f5f7; --card:#fff; --text:#1c2330; --muted:#667085; --line:#e3e6eb;
        --ok:#1a9b57; --bad:#d23b3b; --warn:#c98a00; --accent:#2a6fdb; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#12161d; --card:#1b212b; --text:#e6e9ef; --muted:#97a1b3; --line:#2b3340;
          --ok:#3ecf84; --bad:#ff6b6b; --warn:#f0b429; --accent:#6aa3ff; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text);
       font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; }
header { display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 16px; padding:16px; }
h1 { margin:0; font-size:20px; }
#sub { color:var(--muted); font-size:13px; }
main { display:grid; gap:12px; padding:0 16px 24px; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); }
section { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px; min-width:0; }
section.wide { grid-column:1/-1; }
h2 { margin:0 0 8px; font-size:13px; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); }
.row { display:flex; justify-content:space-between; gap:12px; padding:4px 0; border-bottom:1px solid var(--line); }
.row:last-child { border-bottom:0; }
.row span:first-child { color:var(--muted); }
.row span:last-child { text-align:right; overflow-wrap:anywhere; }
.dot { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:6px; background:var(--muted); }
.dot.ok { background:var(--ok); } .dot.bad { background:var(--bad); }
.mono { font-family:ui-monospace,Menlo,Consolas,monospace; font-size:13px; }
table { width:100%; border-collapse:collapse; }
th, td { text-align:left; padding:5px 8px 5px 0; border-bottom:1px solid var(--line); vertical-align:top; }
th { color:var(--muted); font-weight:500; font-size:12px; }
.scroll { overflow-x:auto; max-height:420px; overflow-y:auto; }
.empty { color:var(--muted); }
.msg { padding:7px 0; border-bottom:1px solid var(--line); overflow-wrap:anywhere; }
.msg:last-child { border-bottom:0; }
.meta { color:var(--muted); font-size:12px; margin-bottom:2px; }
form { display:flex; flex-wrap:wrap; gap:8px; }
input, select, button { font:inherit; color:var(--text); background:var(--bg); border:1px solid var(--line);
                        border-radius:8px; padding:8px 10px; }
input { flex:1 1 220px; min-width:0; }
button { background:var(--accent); color:#fff; border-color:var(--accent); cursor:pointer; }
button:disabled { opacity:.6; cursor:default; }
button.small { padding:2px 10px; font-size:13px; }
button[hidden], option[hidden] { display:none; }
#nodm { background:var(--bg); color:var(--text); border-color:var(--line); }
#result { margin:8px 0 0; font-size:13px; }
#err { color:var(--bad); }
</style>
</head>
<body>
<header>
  <h1>Jalasetu <span id="name"></span></h1>
  <span id="sub">loading ...</span> <span id="err"></span>
</header>
<main>
  <section class="wide"><h2>Send a message</h2>
    <form id="send" autocomplete="off">
      <select id="target" aria-label="Where to">
        <option value="all">All: Meshtastic, MeshCore, LXMF</option>
        <option value="meshtastic">Meshtastic channel</option>
        <option value="meshcore">MeshCore channel</option>
        <option value="lxmf">LXMF subscribers</option>
        <option value="dm" id="dmopt" hidden></option>
      </select>
      <input id="text" maxlength="200" placeholder="Message ..." aria-label="Message" required>
      <button id="go" type="submit">Send</button>
      <button id="nodm" type="button" hidden>Back to channels</button>
    </form>
    <div id="result" class="meta"></div>
  </section>
  <section><h2>Radios</h2><div id="radios"></div></section>
  <section><h2>Reticulum</h2><div id="net"></div></section>
  <section><h2>LXMF</h2><div id="lxmf"></div></section>
  <section><h2>Traffic</h2><div id="counts"></div></section>
  <section class="wide"><h2>Last messages</h2><div class="scroll" id="recent"></div></section>
  <section class="wide"><h2>Meshtastic nodes</h2><div class="scroll" id="nodes"></div></section>
  <section class="wide"><h2>MeshCore contacts</h2><div class="scroll" id="contacts"></div></section>
  <section><h2>Machine</h2><div id="system"></div></section>
  <section><h2>Versions</h2><div id="versions"></div></section>
</main>
<script>
"use strict";
const $ = id => document.getElementById(id);
function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = String(text);
  if (cls) e.className = cls;
  return e;
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); return node; }
function row(label, value, dot) {
  const r = el("div", null, "row"), v = el("span");
  if (dot) v.appendChild(el("span", null, "dot " + dot));
  v.appendChild(document.createTextNode(value === null || value === undefined ? "-" : String(value)));
  r.appendChild(el("span", label)); r.appendChild(v);
  return r;
}
function ago(t, now) {
  if (!t) return "never";
  let s = Math.max(0, now - t);
  if (s < 60) return s + " s ago";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  return Math.floor(s / 86400) + " d ago";
}
function span(s) {
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return (d ? d + " d " : "") + (h || d ? h + " h " : "") + m + " min";
}
function size(n) {
  if (n === null || n === undefined) return "-";
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return (i ? n.toFixed(1) : n) + " " + u[i];
}
function table(head, rows, empty) {
  if (!rows.length) return el("div", empty, "empty");
  const t = el("table"), h = el("tr");
  head.forEach(x => h.appendChild(el("th", x))); t.appendChild(h);
  rows.forEach(cells => {
    const tr = el("tr");
    cells.forEach(c => {
      const td = el("td");
      if (c instanceof Node) td.appendChild(c); else td.textContent = c === null || c === undefined ? "" : String(c);
      tr.appendChild(td);
    });
    t.appendChild(tr);
  });
  return t;
}
let dm = null;   // {network, to, label}: the next message is private
function setDm(network, to, label) {
  dm = { network: network, to: to, label: label };
  const opt = $("dmopt");
  opt.textContent = "Private message to " + label; opt.hidden = false;
  $("target").value = "dm"; $("nodm").hidden = false;
  $("text").placeholder = "Private message to " + label + " ...";
  $("text").focus(); window.scrollTo({ top: 0, behavior: "smooth" });
}
function clearDm() {
  dm = null; $("dmopt").hidden = true; $("nodm").hidden = true;
  $("target").value = "all"; $("text").placeholder = "Message ...";
}
function dmButton(network, to, label) {
  const b = el("button", "DM", "small");
  b.type = "button"; b.addEventListener("click", () => setDm(network, to, label));
  return b;
}
const TYPES = { 1: "client", 2: "repeater", 3: "room", 4: "sensor" };
function render(d) {
  const now = d.bridge.now, B = d.bridge;
  $("name").textContent = B.name.toLowerCase() === "jalasetu" ? "" : B.name;
  $("sub").textContent = "running for " + span(now - B.started) + " · " +
    new Date(now * 1000).toLocaleString();

  const radios = clear($("radios"));
  Object.keys(d.radios).forEach(k => {
    const r = d.radios[k], title = k === "meshtastic" ? "Meshtastic" : "MeshCore";
    radios.appendChild(row(title, r.connected ? "connected" : "not connected", r.connected ? "ok" : "bad"));
    radios.appendChild(row("↳ channel", r.channel + " (slot " + r.slot + ")"));
    if (r.channel_ok === false) radios.appendChild(row("↳ channel on the radio", "missing or other name", "bad"));
    if (r.radio_name) radios.appendChild(row("↳ radio name", r.radio_name));
    radios.appendChild(row("↳ sent / failed / dropped", r.sent + " / " + r.failed + " / " + r.dropped));
    radios.appendChild(row("↳ last sent", ago(r.last_sent, now)));
    if (r.queued) radios.appendChild(row("↳ waiting to send", r.queued));
  });
  if (!Object.keys(d.radios).length) radios.appendChild(el("div", "no radio configured", "empty"));

  const net = clear($("net"));
  if (!d.reticulum) net.appendChild(el("div", "no answer from rnsd", "empty"));
  else {
    net.appendChild(row("Transport", d.reticulum.transport ? "on" : "off"));
    d.reticulum.interfaces.forEach(i => {
      net.appendChild(row(/@rns\//.test(i.name) ? "program connected to rnsd" : i.name, i.up ? "up" : "down", i.up ? "ok" : "bad"));
      net.appendChild(row("↳ in / out", size(i.rx) + " / " + size(i.tx)));
    });
  }

  const x = d.lxmf, lx = clear($("lxmf"));
  lx.appendChild(row("Address", x.address, null)).lastChild.classList.add("mono");
  lx.appendChild(row("Name", x.name));
  lx.appendChild(row("Subscribers", x.subscribers.length + " of " + x.max_subscribers));
  lx.appendChild(row("Operators / blocked / allowed", x.operators + " / " + x.blocked + " / " + x.allowed));
  lx.appendChild(row("Last announce", ago(x.last_announce, now)));
  if (x.subscribers.length) {
    lx.appendChild(table(["Subscriber", "Last wrote", ""],
      x.subscribers.map(s => [s.address + " ...", ago(s.last_seen, now), dmButton("lxmf", s.id, s.address + " ...")]), ""));
  }

  const c = d.traffic.counts, cn = clear($("counts"));
  [["meshtastic", "from Meshtastic"], ["meshcore", "from MeshCore"], ["lxmf", "from LXMF"],
   ["web", "sent from this page"], ["loops_stopped", "loops stopped"], ["dropped", "dropped (queue full)"]].forEach(p =>
    cn.appendChild(row(p[1], c[p[0]] || 0)));
  cn.appendChild(row("Waiting in router", d.traffic.queued));

  const recent = clear($("recent"));
  if (!d.traffic.recent.length) recent.appendChild(el("div", "No messages since the bridge started.", "empty"));
  d.traffic.recent.forEach(m => {
    const item = el("div", null, "msg");
    item.appendChild(el("div", new Date(m.time * 1000).toLocaleTimeString() + " · " + m.from + " · " +
      m.sender + (m.channel ? " / " + m.channel : "") + " → " + m.to.join(", "), "meta"));
    item.appendChild(el("div", m.text));
    recent.appendChild(item);
  });

  const nodes = (d.radios.meshtastic && d.radios.meshtastic.nodes) || [];
  nodes.sort((a, b) => (b.heard || 0) - (a.heard || 0));
  clear($("nodes")).appendChild(table(["", "Name", "Short", "ID", "SNR", "Hops", "Heard"],
    nodes.slice(0, 100).map(n => [
      n.id && !n.this_radio ? dmButton("meshtastic", n.id, n.long || n.short || n.id) : "",
      n.long + (n.this_radio ? " (this radio)" : ""), n.short, n.id,
      n.snr === null || n.snr === undefined ? "-" : n.snr + " dB",
      n.hops === null || n.hops === undefined ? "-" : n.hops, ago(n.heard, now)]),
    "No nodes known."));

  const contacts = ((d.radios.meshcore && d.radios.meshcore.contacts) || []).slice();
  contacts.sort((a, b) => (b.heard || 0) - (a.heard || 0));
  clear($("contacts")).appendChild(table(["", "Name", "Type", "Hops", "Heard"],
    contacts.slice(0, 100).map(c => [
      c.type === 1 || c.type === 3 ? dmButton("meshcore", c.id, c.name || c.id.slice(0, 8)) : "",
      c.name, TYPES[c.type] || "-", c.hops === null || c.hops === undefined ? "flood" : c.hops, ago(c.heard, now)]),
    "No contacts known."));

  const s = d.system, sy = clear($("system"));
  sy.appendChild(row("Host", s.host + " (" + s.machine + ")"));
  sy.appendChild(row("Up for", s.uptime === null ? "-" : span(s.uptime)));
  sy.appendChild(row("Load 1 / 5 / 15 min", s.load ? s.load.join(" / ") : "-"));
  sy.appendChild(row("Temperature", s.temperature === null ? "-" : s.temperature + " °C"));
  sy.appendChild(row("Memory", s.memory ? size(s.memory.total - s.memory.available) + " of " + size(s.memory.total) : "-"));
  sy.appendChild(row("Disk", s.disk ? size(s.disk.used) + " of " + size(s.disk.total) : "-"));
  sy.appendChild(row("Clock", new Date(s.time * 1000).toLocaleString() + " (" + s.zone + ")"));

  const v = clear($("versions"));
  Object.keys(d.versions).forEach(k => v.appendChild(row(k, d.versions[k])));
}
$("send").addEventListener("submit", async ev => {
  ev.preventDefault();
  const go = $("go"), out = $("result"), text = $("text").value;
  go.disabled = true; out.textContent = "sending ...";
  try {
    const privately = $("target").value === "dm" && dm;
    const res = await fetch(privately ? "/api/dm" : "/api/send", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(privately ? { network: dm.network, to: dm.to, text: text }
                                     : { target: $("target").value, text: text }) });
    const d = await res.json();
    if (!d.ok) throw new Error(d.error || ("HTTP " + res.status));
    out.textContent = privately ? "sent to " + dm.label : "queued: " + Object.keys(d.sent).map(k =>
      k + (k === "lxmf" ? " (" + d.sent[k] + " recipients)" : "")).join(", ");
    $("text").value = "";
    refresh();
  } catch (e) {
    out.textContent = "not sent: " + e.message;
  } finally { go.disabled = false; }
});
$("nodm").addEventListener("click", clearDm);
$("target").addEventListener("change", () => { if ($("target").value !== "dm") clearDm(); });
let failures = 0;
async function refresh() {
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    render(await res.json());
    failures = 0; $("err").textContent = "";
  } catch (e) {
    failures++;
    $("err").textContent = "no connection (" + e.message + ")";
  }
}
refresh();
setInterval(refresh, 5000);
</script>
</body>
</html>
"""
