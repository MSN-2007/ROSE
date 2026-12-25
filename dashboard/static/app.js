"use strict";
// ROSE dashboard. All text reaches the page through textContent, so nothing a tool returns can run as HTML.

const $ = (id) => document.getElementById(id);
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k in el && k !== "list") el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return el;
}

// ── Session ────────────────────────────────────────────────────────────────
const opened = Date.now(), atHome = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
let token = document.querySelector("meta[name=rose-token]").content || sessionStorage.getItem("rose_token") || "";

async function resume() {
  const device = localStorage.getItem("rose_device");
  if (device) {
    const res = await fetch("/api/device-login", { method: "POST", body: JSON.stringify({ device_token: device }) }).catch(() => null);
    const data = res && res.ok ? await res.json() : null;
    if (data) { token = data.token; sessionStorage.setItem("rose_token", token); return true; }
    if (res && res.status === 401) localStorage.removeItem("rose_device");
    if (!res) return false;
  }
  // On ROSE's own computer the page carries its key, and a restart makes a new one.
  if (atHome && Date.now() - opened > 3000) location.reload();
  else location.replace("/login");
  return false;
}

async function api(path, options = {}) {
  const send = () => fetch(path, {
    method: options.method || (options.body ? "POST" : "GET"),
    headers: { Authorization: `Bearer ${token}` },
    body: options.body instanceof FormData ? options.body : options.body && JSON.stringify(options.body),
  });
  let res;
  try {
    res = await send();
    if (res.status === 401 && await resume()) res = await send();
  } catch { return { ok: false, error: "Can't reach ROSE. Check that it is running." }; }
  if (options.blob) return res.ok ? res.blob() : null;
  return res.json().catch(() => ({ ok: false, error: `ROSE answered with an error (${res.status}).` }));
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 4500);
}
// Run a request, say what happened, and refresh the page if it worked.
async function act(promise, done, refresh = true) {
  const res = await promise;
  if (res.ok === false) toast(res.error || res.message || "That didn't work.");
  else { toast(typeof done === "function" ? done(res) : res.message || done); if (refresh) show(current, false); }
  return res;
}

// ── The rose ───────────────────────────────────────────────────────────────
// A rose curve, r = cos(kθ), layered three deep. How far it opens follows ROSE's state.
const rose = { state: "idle", open: 0.45, turn: 0, level: 0, place: "home", canvases: new Set() };
const TARGET = { offline: 0.16, idle: 0.55, listening: 0.8, thinking: 0.68, speaking: 1 };

function drawRose(canvas, t) {
  const size = canvas.clientWidth, dpr = Math.min(devicePixelRatio || 1, 2);
  if (!size) return;
  if (canvas.width !== Math.round(size * dpr)) canvas.width = canvas.height = Math.round(size * dpr);
  const c = canvas.getContext("2d"), css = getComputedStyle(document.documentElement);
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, size, size);
  c.translate(size / 2, size / 2);
  const beat = rose.state === "speaking" ? Math.sin(t / 130) * 0.05 : Math.sin(t / 1400) * 0.02;
  c.fillStyle = c.strokeStyle = css.getPropertyValue(rose.state === "offline" ? "--quiet" : "--petal");
  for (const [layer, scale] of [1, 0.76, 0.5].entries()) {
    const radius = size * 0.47 * scale * (0.42 + 0.58 * rose.open + beat);
    c.save();
    c.rotate(rose.turn * (layer % 2 ? -1 : 1) + layer * 0.5);
    c.beginPath();
    for (let i = 0; i <= 720; i++) {
      const a = (i / 720) * Math.PI * 2;
      const r = radius * Math.pow(Math.abs(Math.cos(2.5 * a)), 0.35 + (1 - rose.open) * 0.5);
      c.lineTo(r * Math.cos(a), r * Math.sin(a));
    }
    c.closePath();
    c.globalAlpha = 0.22 + layer * 0.1;
    c.fill();
    if (size > 60) { c.globalAlpha = 0.6; c.lineWidth = 1.2; c.stroke(); }
    c.restore();
  }
  c.globalAlpha = 1;
  c.fillStyle = css.getPropertyValue("--pollen");
  c.beginPath(); c.arc(0, 0, size * 0.045 * (1 + beat * 3), 0, 7); c.fill();
}
let last = 0;
function animate(t) {
  const dt = Math.min(50, t - last); last = t;
  rose.open += (TARGET[rose.state] - rose.open) * Math.min(1, dt / 260);
  rose.turn += dt * (rose.state === "thinking" ? 0.0011 : 0.00007);
  for (const c of rose.canvases) c.isConnected ? drawRose(c, t) : rose.canvases.delete(c);
  if (!reduced) requestAnimationFrame(animate);
}
// The 3D version, behind the page. Without WebGL the flat rose above stays.
let scene = null;
async function start3d() {
  try {
    const { start } = await import("/static/scene.js");
    scene = start($("scene"), rose, { still: reduced });
    document.documentElement.classList.add("three");
  } catch (e) { console.info("3D is off:", e.message); }
}
function place() {
  const chat = current === "chat";
  rose.place = chat && !items.length && !draft ? "home" : "side";
  $("scene").classList.toggle("quiet", !chat);
  $("scene").classList.toggle("beside", rose.place === "side");
  scene?.refresh();
}
function roseCanvas() {
  const c = h("canvas", { "aria-hidden": "true" });
  rose.canvases.add(c);
  return c;
}
const STATUS = { offline: "Reconnecting to ROSE…", idle: "Ready", listening: "Listening", thinking: "Working on it…", speaking: "Speaking" };
function setState(state) {
  rose.state = state;
  if ($("status")) $("status").textContent = STATUS[state];
  sendButton();
  if (reduced) { rose.open = TARGET[state]; requestAnimationFrame(animate); scene?.refresh(); }
}
// While ROSE works, Send becomes Stop. Typing a follow-up turns it back.
function sendButton() {
  const button = $("send");
  if (!button) return;
  const stop = (rose.state === "thinking" || rose.state === "speaking") && !$("message").value.trim();
  button.textContent = stop ? "Stop" : "Send";
  button.dataset.stop = stop ? "1" : "";
}
const rest = () => setState(mic || dictation ? "listening" : "idle");

// ── Text formatting ────────────────────────────────────────────────────────
function inline(text) {
  const out = [];
  const re = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)\]]+)/g;
  let at = 0, m;
  while ((m = re.exec(text))) {
    out.push(text.slice(at, m.index));
    if (m[1]) out.push(h("code", {}, m[1]));
    else if (m[2]) out.push(h("strong", {}, m[2]));
    else out.push(h("a", { href: m[4] || m[5], target: "_blank", rel: "noopener noreferrer" }, m[3] || m[5]));
    at = re.lastIndex;
  }
  out.push(text.slice(at));
  return out;
}
function codeBlock(text) {
  return h("div", { class: "code" }, h("pre", {}, text), h("button", { type: "button", onclick: async (e) => {
    try { await navigator.clipboard.writeText(text); e.target.textContent = "Copied"; } catch { toast("Select the text to copy it."); }
  } }, "Copy"));
}
function diffBlock(text) {
  const kind = (l) => (/^(\+\+\+|---|@@)/.test(l) ? "at" : { "+": "add", "-": "cut" }[l[0]] || "");
  return h("pre", { class: "diff" }, text.split("\n").map((l) => h("span", { class: kind(l) }, `${l}\n`)));
}
function rich(text) {
  const out = [];
  for (const [i, part] of text.split(/```[^\n]*\n?/).entries()) {
    if (i % 2) { out.push(codeBlock(part.trimEnd())); continue; }
    let list = null, para = [];
    const flush = () => { if (para.length) out.push(h("p", {}, para.flatMap((l, n) => (n ? [h("br"), ...inline(l)] : inline(l))))); para = []; };
    for (const line of part.split("\n")) {
      const item = line.match(/^\s*(?:([-*•])|\d+[.)])\s+(.*)/), head = line.match(/^#{1,4}\s+(.*)/);
      if (item) {
        flush();
        const tag = item[1] ? "UL" : "OL";
        if (list?.tagName !== tag) { list = h(tag.toLowerCase()); out.push(list); }
        list.append(h("li", {}, inline(item[2])));
      } else {
        list = null;
        if (head) { flush(); out.push(h("h3", {}, inline(head[1]))); }
        else if (line.trim()) para.push(line);
        else flush();
      }
    }
    flush();
  }
  return out;
}

// ── Live connection ────────────────────────────────────────────────────────
let socket, retry = 1000, items = [], draft = null, pending = [];
const speakReplies = () => localStorage.getItem("rose_speak") === "1";
const wsUrl = (path) => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`;

function connect() {
  socket = new WebSocket(wsUrl("/ws"));
  socket.onopen = () => { socket.send(JSON.stringify({ token })); };
  socket.onmessage = (e) => handle(JSON.parse(e.data));
  socket.onclose = async (e) => {
    setState("offline");
    if (e.code === 4001 && !(await resume())) return;
    setTimeout(connect, retry);
    retry = Math.min(retry * 1.7, 15000);
  };
}
function handle(ev) {
  switch (ev.type) {
    case "history": retry = 1000; items = ev.items; draft = null; rest(); renderLog(); refreshPending(); refreshEngine(); break;
    case "log":
      draft = null; items.push(ev); renderLog();
      if (ev.speaker === "rose") { rest(); say(ev.text); }
      break;
    case "learned": items.push(ev); renderLog(); break;
    case "thinking": if (ev.on) setState("thinking"); else rest(); break;
    case "delta": draft = (draft ? draft + " " : "") + ev.text; renderLog(); break;
    case "tool": showTool(ev); break;
    case "meeting": showRecording(ev); if (current === "meetings") void show("meetings", false); break;
    case "approval": settleStep(ev); void refreshPending(); if (current === "approvals") void show("approvals", false); break;
  }
}
// Each step ROSE takes shows as one line that updates when it finishes.
function showTool(ev) {
  if (ev.status === "running") {
    if ($("status")) $("status").textContent = `Using ${ev.name.replaceAll("_", " ")}…`;
    draft = null;
    items.push(ev);
  } else {
    const step = items.findLast((i) => i.type === "tool" && i.name === ev.name && i.status === "running");
    if (step) step.status = ev.status;
  }
  renderLog();
}
function settleStep(ev) {
  const status = { executed: "ok", failed: "error", rejected: "rejected", expired: "expired" }[ev.event];
  const step = status && items.findLast((i) => i.type === "tool" && i.status === "pending" && i.detail === ev.entry?.description);
  if (step) { step.status = status; renderLog(); }
}
function say(text) {
  if (!speakReplies() || !window.speechSynthesis) return;
  const u = new SpeechSynthesisUtterance(text.replace(/```[\s\S]*?```|https?:\/\/\S+|[*_#`]/g, " ").slice(0, 1200));
  const hindi = /[\u0900-\u097f]/.test(text) || /\b(hai|hain|karo|kiya|nahi|kya|mein|aap|gaya|raha)\b/i.test(text);
  if (hindi && (u.voice = speechSynthesis.getVoices().find((v) => v.lang.startsWith("hi")) || null)) u.lang = "hi-IN";
  u.onstart = () => setState("speaking");
  u.onend = rest;
  speechSynthesis.speak(u);
}
async function refreshPending() {
  const data = await api("/api/security/pending");
  pending = data.pending || [];
  drawNav();
  const box = $("notice");
  box.hidden = !pending.length || current === "approvals";
  if (box.hidden) return;
  const first = pending[0];
  box.replaceChildren(h("span", {}, pending.length > 1 ? `${pending.length} actions need your approval.` : `Needs your approval: ${first.description}`),
    h("button", { onclick: () => show("approvals") }, pending.length > 1 ? "Review them" : "Review it"));
}
// While a meeting is recorded, every page on every device says so.
function showRecording(m) {
  const bar = $("recording");
  bar.hidden = !m?.recording;
  if (m?.recording) bar.replaceChildren(h("span", {}, "Recording a meeting on ROSE's computer"), h("button", { onclick: stopMeeting }, "Stop and write it down"));
}
function stopMeeting() {
  toast("The microphone is off. Writing it down can take a few minutes.");
  void act(api("/api/meetings/stop", { body: {} }), "The meeting notes are ready.", false).then(() => { if (current === "meetings") void show("meetings", false); });
}
let engine = null;
async function refreshEngine() {
  const before = !!engine?.needs_model;
  engine = await api("/api/overview");
  drawNav(); showRecording(engine.meeting);
  if (!!engine.needs_model !== before && current === "chat" && !$("message")?.value) void show("chat", false);
}

// ── Microphone ─────────────────────────────────────────────────────────────
let mic = null, dictation = null;
const RATE = 16000;

// Open the microphone and pass on 16 kHz int16 blocks. The loudness also moves the rose.
async function openMic(onblock) {
  if (!navigator.mediaDevices || !window.AudioWorkletNode) { toast("The microphone needs https or localhost. Connect with the code from Settings."); return null; }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
  catch (e) { toast(e.name === "NotFoundError" ? "No microphone was found." : "Microphone access was blocked. Allow it in your browser's site settings."); return null; }
  const ctx = new AudioContext();
  await ctx.audioWorklet.addModule("/static/mic.js");
  const node = new AudioWorkletNode(ctx, "mic");
  node.port.onmessage = (e) => {
    const block = new Int16Array(e.data);
    let sum = 0;
    for (const x of block) sum += x * x;
    const loud = Math.sqrt(sum / block.length) / 32768;
    rose.level = Math.min(1, loud * 9);
    onblock(block, loud);
  };
  ctx.createMediaStreamSource(stream).connect(node);
  node.connect(ctx.destination);
  return { close() { node.port.onmessage = null; stream.getTracks().forEach((t) => t.stop()); ctx.close(); rose.level = 0; } };
}

// Talk: a spoken conversation. ROSE hears you, answers and listens again.
async function toggleMic() {
  if (mic) { mic.stop(); return; }
  if (dictation) await dictation.stop();
  const ws = new WebSocket(wsUrl("/ws/phone-audio"));
  ws.onopen = () => ws.send(JSON.stringify({ token }));
  const input = await openMic((block) => { if (ws.readyState === 1 && rose.state !== "speaking") ws.send(block.buffer); });
  if (!input) { ws.close(); return; }
  mic = { stop() { input.close(); ws.close(); mic = null; rest(); micButtons(); } };
  ws.onclose = () => mic?.stop();
  rest(); micButtons();
}

// Dictate: voice to text. Each phrase is written into the message box when you pause, ready to edit.
async function toggleDictation() {
  if (dictation) { await dictation.stop(); return; }
  if (mic) mic.stop();
  let blocks = [], quiet = 0, voiced = 0, line = Promise.resolve();
  const flush = () => {
    const speech = blocks, enough = voiced >= RATE * 0.25;
    blocks = []; quiet = voiced = 0;
    if (!enough) return;
    line = line.then(async () => {
      const res = await fetch("/api/transcribe", { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: new Blob(speech) })
        .then((r) => r.json()).catch(() => ({ ok: false, error: "Can't reach ROSE. Check that it is running." }));
      if (res.ok) insertText(res.text); else { toast(res.error); if (dictation) void dictation.stop(); }
    });
  };
  const input = await openMic((block, loud) => {
    blocks.push(block);
    if (loud > 0.008) { voiced += block.length; quiet = 0; } else quiet += block.length;
    if (!voiced && blocks.length > 4) blocks.shift();   // keep only a moment of silence before speech
    const length = blocks.length * block.length;
    if ((voiced && quiet > RATE * 0.7) || length > RATE * 25) flush();
  });
  if (!input) return;
  dictation = { async stop() {
    input.close(); dictation = null; micButtons(); flush();
    if ($("status")) $("status").textContent = "Writing it down…";
    await line; rest();
  } };
  rest(); micButtons();
}
// Record a short clip as 16 kHz int16. Stops by itself after `seconds`, or when the returned stop() is called.
async function record(seconds, ontick = () => {}) {
  if (mic) mic.stop();
  if (dictation) await dictation.stop();
  const blocks = [];
  let count = 0, finish;
  const done = new Promise((r) => { finish = r; });
  const input = await openMic((b) => { blocks.push(b); count += b.length; ontick(count / RATE); if (count >= seconds * RATE) finish(); });
  if (!input) return null;
  return { stop: finish, clip: done.then(() => { input.close(); return new Blob(blocks); }) };
}
const base64 = (blob) => new Promise((r) => { const f = new FileReader(); f.onload = () => r(f.result.split(",")[1]); f.readAsDataURL(blob); });

function wakeBlock(s) {
  const clips = [], need = 5;
  const phrase = h("input", { id: "phrase", value: s.wake_phrase, maxLength: 40, oninput: () => { clips.length = 0; draw(); } });
  const note = h("p", { class: "hint", role: "status" }), say = h("button", { onclick: async () => {
    say.disabled = true;
    const r = await record(2.2);
    if (r) { note.textContent = `Say “${phrase.value}” now…`; clips.push(await base64(await r.clip)); }
    draw();
  } }), teach = h("button", { class: "primary", onclick: async () => {
    teach.disabled = say.disabled = true;
    note.textContent = "Learning. This takes up to a minute…";
    const r = await api("/api/voice/wake", { body: { phrase: phrase.value, recordings: clips } });
    if (!r.ok) clips.length = 0;
    draw(); note.textContent = r.ok ? r.message : r.error;
  } }, "Learn it");
  function draw() {
    say.disabled = clips.length >= need; teach.disabled = clips.length < need;
    say.textContent = clips.length ? `Record again (${clips.length} of ${need})` : "Record it";
    note.textContent = clips.length >= need ? "Ready to learn." : "";
  }
  draw();
  return block("Wake phrase", h("p", { class: "hint" }, "“Hey Rose” is built in. To use another phrase, or to help ROSE recognise your voice, record it five times. ROSE keeps what it learned, not the recordings."),
    h("div", { class: "form" }, h("div", {}, h("label", { htmlFor: "phrase" }, "Phrase"), phrase)), h("div", { class: "row" }, say, teach), note);
}

function cloneBlock(s) {
  const note = h("p", { class: "hint", role: "status" }, s.voice_sample ? "A voice is saved." : "");
  const mine = h("input", { type: "checkbox", id: "mine", onchange: () => draw() }), licence = h("input", { type: "checkbox", id: "licence", onchange: () => draw() });
  let live = null;
  const button = h("button", { onclick: async () => {
    if (live) { live.stop(); return; }
    live = await record(30, (t) => { note.textContent = `Recording: ${Math.floor(t)} of 30 seconds. Read anything aloud.`; });
    if (!live) return;
    draw();
    const clip = await live.clip;
    live = null; draw();
    const r = await fetch("/api/voice/sample?consent=true&licence=true", { method: "POST", headers: { Authorization: `Bearer ${token}` }, body: clip }).then((x) => x.json()).catch(() => ({ ok: false, error: "Can't reach ROSE. Check that it is running." }));
    note.textContent = r.ok ? r.message : r.error;
  } });
  const draw = () => { button.textContent = live ? "Stop recording" : s.voice_sample ? "Record a new voice" : "Record the voice"; button.disabled = !live && !(mine.checked && licence.checked); };
  draw();
  return block("Your own voice", h("p", { class: "hint" }, "ROSE can speak in a voice copied from a short recording. It runs on this computer. Install it once with: python setup.py --voice-cloning"),
    h("label", { class: "switch" }, mine, "This is my voice, or I have the speaker's permission."),
    h("label", { class: "switch" }, licence, h("span", {}, "I accept the ", h("a", { href: "https://huggingface.co/coqui/XTTS-v2/blob/main/LICENSE.txt", target: "_blank", rel: "noreferrer" }, "voice model's licence"), ", which allows non-commercial use only.")),
    h("div", { class: "row" }, button, s.voice_sample && h("button", { onclick: () => act(api("/api/voice/sample", { method: "DELETE" }), "Voice deleted.") }, "Delete the voice")), note);
}

// The codes are SVGs made by this server, parsed as image documents.
function qrCode(source) {
  const svg = new DOMParser().parseFromString(source, "image/svg+xml").documentElement;
  return source && svg.tagName === "svg" ? h("div", { class: "qr" }, document.importNode(svg, true)) : "";
}
function invitation(r) {
  return [h("div", { class: "invites" },
    h("div", {}, h("h3", {}, "In the phone's browser"), qrCode(r.qr), h("p", {}, "Scan this, or open ", h("b", {}, r.url), " and enter:"), h("p", { class: "key" }, r.key)),
    h("div", {}, h("h3", {}, "In the ROSE Android app"), qrCode(r.app_qr), h("p", {}, "Choose Scan the code in the app."), h("button", { onclick: () => navigator.clipboard.writeText(r.app_link).then(() => toast("Copied.")) }, "Copy the code as text"))),
    h("p", { class: "hint" }, "Use one of them. It works once, for 10 minutes.")];
}
function phonesBlock(s, away) {
  const pair = h("div", { class: "block" });
  const invite = async (path, body) => {
    const r = await api(path, { method: "POST", ...(body ? { body } : {}) });
    if (r.allow_url) pair.replaceChildren(h("p", {}, r.message), h("p", {}, h("a", { href: r.allow_url, target: "_blank", rel: "noreferrer" }, "Open the Tailscale page")));
    else if (!r.ok || !r.key) toast(r.error || r.message);
    else pair.replaceChildren(...invitation(r));
  };
  return block("Phones", h("p", { class: "hint" }, "On the same Wi-Fi, the browser warns about the certificate once, because this computer made it. The app checks it for you."),
    h("div", { class: "row" }, h("button", { onclick: () => invite("/api/remote") }, "Connect a phone"),
      s.devices > 0 && h("button", { onclick: () => act(api("/api/revoke-devices", { method: "POST" }), (r) => `Disconnected ${r.revoked}.`) }, `Disconnect all (${s.devices})`)),
    h("h3", {}, "Away from home"), h("p", { class: "hint" }, `Reach ROSE from anywhere through your own Tailscale network. ${away.message || ""}`),
    h("div", { class: "row" }, away.state === "ready" && h("button", { onclick: () => invite("/api/away", { on: true }) }, away.on ? "Connect a phone from anywhere" : "Turn on"),
      away.on && h("button", { onclick: () => act(api("/api/away", { body: { on: false } }), "Turned off.") }, "Turn off")), pair);
}
// Large parts that are not in the first install.
const adding = new Set();
let needsRestart = false;
async function restart() {
  const r = await api("/api/app/restart", { method: "POST" });
  if (r.ok === false) { toast(r.error); return; }
  toast("ROSE is starting again. This page comes back by itself.");
}
const gb = (n) => (n / 1e9).toFixed(1);
// Getting a language model: shown in the chat until there is one, and in Settings.
function modelSetup(done) {
  const box = h("div", { class: "setup" });
  let watched = false;   // only a download seen running is announced, or Settings would redraw without end
  const draw = async () => {
    const m = await api("/api/models"), d = m.download || {};
    if (m.ok === false) { box.replaceChildren(empty(m.error)); return; }
    if (d.active) {
      watched = true;
      const share = d.total ? d.done / d.total : 0;
      box.replaceChildren(h("h2", {}, `Getting ${d.model}`), h("progress", { max: 1, ...(d.total ? { value: share } : {}), "aria-label": "Download" }),
        h("p", { class: "hint" }, d.total ? `${d.step}: ${gb(d.done)} of ${gb(d.total)} GB. You can close this page. ROSE has to stay open.` : `${d.step}…`),
        h("div", { class: "row" }, h("button", { onclick: async () => { await api("/api/models/download", { method: "DELETE" }); setTimeout(draw, 1200); } }, "Stop")));
      if (box.isConnected) setTimeout(draw, 1000);
      return;
    }
    if (watched && done && d.step === "Ready" && !d.error) { done(); return; }
    const get = (name) => async () => { const r = await api("/api/models/download", { body: { model: name } }); if (r.ok === false) toast(r.error); void draw(); };
    const problem = d.error && h("p", { class: "bad" }, d.error);
    const online = h("details", {}, h("summary", {}, "Use Google Gemini instead, with nothing to download"),
      form("Save and start again", async (v) => { const r = await act(api("/api/settings", { body: { mode: "gemini", gemini_api_key: v.key } }), "Saved.", false); if (r.ok !== false) await restart(); },
        field("Gemini API key", "key", { type: "password", required: true, autocomplete: "off" }, "Your voice and requests then go to Google.")));
    if (!m.running) box.replaceChildren(h("h2", {}, m.installed ? "Ollama isn't running" : "One step before we can talk"),
      h("p", {}, m.installed ? "Ollama runs the language model on this computer. ROSE can start it." : "ROSE thinks with a language model on this computer, so your words stay here. A free program called Ollama runs it."), problem,
      h("div", { class: "row" }, !m.installed && h("a", { class: "button primary", href: m.guide, target: "_blank", rel: "noreferrer" }, "Get Ollama"),
        h("button", { class: m.installed ? "primary" : "", onclick: async (e) => { e.target.disabled = true; const r = await api("/api/models/wake", { method: "POST" }); if (!r.running) toast("I can't find Ollama yet. Finish installing it, then try again."); void draw(); } }, m.installed ? "Start Ollama" : "I've installed it")), online);
    else if (!m.models.length) box.replaceChildren(h("h2", {}, "Pick a language model"), h("p", {}, "It is downloaded once, a few gigabytes, and then works without internet."), problem,
      h("div", { class: "row" }, h("button", { class: "primary", onclick: get(m.best) }, `Get ${m.best}, best for this computer`), m.small && h("button", { onclick: get(m.small) }, `Get ${m.small}, smaller but weaker`)), online);
    else box.replaceChildren(problem || "", h("p", { class: "hint" }, `On this computer: ${m.models.join(", ")}`),
      h("details", {}, h("summary", {}, "Get another model"), form("Download", async (v) => { await get(v.model)(); }, field("Model name", "model", { required: true, placeholder: m.best }, "Any name from ollama.com/library. ROSE switches to it when it is ready."))));
  };
  void draw();
  return box;
}
// Chats and settings from another ROSE folder on this computer.
function moveBlock() {
  const box = h("div", { class: "form" });
  const move = async (folder) => {
    const r = await api("/api/app/move", { body: { folder } });
    toast(r.ok === false ? r.error : "Bringing everything over. ROSE starts again and this page comes back.");
  };
  void (async () => {
    const m = await api("/api/app/move");
    if (m.ok === false) { box.replaceChildren(empty(m.error)); return; }
    box.replaceChildren(m.result.message ? h("p", { class: m.result.ok ? "" : "bad" }, m.result.message) : "",
      h("p", { class: "hint" }, "Brings chats, memory, settings, keys and learned skills here. They replace what is here now, which is kept in the backups folder. The other folder isn't changed."),
      m.found.length ? h("ul", { class: "list" }, m.found.map((f) => h("li", {}, h("div", {}, h("b", {}, f.folder), h("p", {}, `${f.chats} chat${f.chats === 1 ? "" : "s"}${f.used ? `, last used ${when(f.used * 1000)}` : ""}`)), h("button", { onclick: () => move(f.folder) }, "Bring over")))) : empty("No other ROSE was found in the usual places."),
      h("details", {}, h("summary", {}, "Choose another folder"), form("Bring over", (v) => move(v.folder), field("Folder", "folder", { required: true, placeholder: "C:\\Users\\you\\ROSE" }, "The one that holds main.py."))));
  })();
  return block("Move from another ROSE", box);
}
function appBlock() {
  const news = h("div", {});
  const check = async () => {
    news.replaceChildren(empty("Looking on GitHub…"));
    const r = await api("/api/app/check", { method: "POST" });
    news.replaceChildren(...(r.ok === false ? [h("p", { class: "bad" }, r.error)] : !r.count ? [empty("ROSE is up to date.")]
      : [r.version ? h("p", {}, `ROSE ${r.version} is available.`) : "", h("ul", { class: "list" }, r.news.map((n) => li(n))), h("div", { class: "row" }, h("button", { class: "primary", onclick: async (e) => {
        e.target.disabled = true;
        const u = await act(api("/api/app/update", { method: "POST" }), "Updated.", false);
        if (u.ok === false) news.replaceChildren(h("p", { class: "bad" }, u.error)); else await restart();
      } }, "Update and start again"))]));
  };
  if (engine?.update?.count && atHome) void check();
  return block("ROSE itself", h("div", { class: "row", id: "itself" }, atHome && h("button", { onclick: check }, "Check for updates"), h("button", { onclick: restart }, "Start again"),
    atHome && navigator.userAgent.includes("Windows") && h("button", { onclick: () => act(api("/api/app/shortcut", { method: "POST" }), "Done.", false) }, "Put ROSE on the desktop"),
    atHome && h("button", { onclick: async () => { const r = await api("/api/app/close", { method: "POST" }); toast(r.ok === false ? r.error : "ROSE is closed. You can close this window."); } }, "Close ROSE")), news);
}
function extrasBlock(list) {
  const add = async (x) => {
    adding.add(x.id);
    toast(`Downloading ${x.megabytes} MB. You can keep using ROSE.`);
    if (current === "settings") void show("settings", false);
    const r = await api(`/api/extras/${x.id}`, { method: "POST" });
    adding.delete(x.id);
    toast(r.message || r.error || "That didn't work.");
    needsRestart ||= !!r.restart;
    if (current === "settings") void show("settings", false);
  };
  return block("Extra parts", h("p", { class: "hint" }, "ROSE starts small. Add what you want to use, then start ROSE again."),
    rows(list, (x) => li(`${x.title}, ${x.megabytes} MB`, x.about, x.added ? h("span", { class: "good" }, "Added") : adding.has(x.id) ? h("span", {}, "Adding…") : h("button", { onclick: () => add(x) }, "Add"))),
    needsRestart && h("div", { class: "row" }, h("button", { class: "primary", onclick: restart }, "Start ROSE again")));
}
function clusterBlock(c) {
  if (!c.running) return block("Several computers as one", h("p", { class: "hint" }, "exo joins the computers on your network to run a model that is too large for one. Install and start it on each, then come back here. ", h("a", { href: c.guide, target: "_blank", rel: "noreferrer" }, "How to install exo")));
  const pick = h("select", { id: "cluster-model" }, c.models.map((m) => h("option", { value: m }, c.loaded.includes(m) ? `${m} (loaded)` : m)));
  return block("Several computers as one", h("p", { class: "hint" }, `exo is running on ${c.computers || "your"} computer${c.computers === 1 ? "" : "s"}.`),
    c.models.length ? h("div", { class: "form" }, h("div", {}, h("label", { htmlFor: "cluster-model" }, "Model"), pick)) : empty("exo has no models to offer yet."),
    c.models.length > 0 && h("div", { class: "row" }, h("button", { onclick: () => act(api("/api/cluster", { body: { model: pick.value } })) }, "Use this model")));
}
function insertText(text) {
  const box = $("message");
  if (!box || !text) return;
  const from = box.selectionStart, before = box.value.slice(0, from);
  box.setRangeText((before && !/\s$/.test(before) ? " " : "") + text, from, box.selectionEnd, "end");
  box.dispatchEvent(new Event("input"));
}
function micButtons() {
  for (const [id, on, off, live] of [["mic", "Stop talking", "Talk", mic], ["dictate", "Stop", "Dictate", dictation]]) {
    const b = $(id);
    if (b) { b.textContent = live ? on : off; b.classList.toggle("live", !!live); }
  }
}
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "m" && current === "chat") { e.preventDefault(); void toggleDictation(); }
});

// ── Pages ──────────────────────────────────────────────────────────────────
const page = (title, intro, ...blocks) => h("div", { class: "page" }, h("header", {}, h("h1", {}, title), intro && h("p", {}, intro)), ...blocks);
const block = (title, ...kids) => h("section", { class: "block" }, title && h("h2", {}, title), ...kids);
const empty = (text) => h("p", { class: "empty" }, text);
const rows = (data, make, none) => (data && data.length ? h("ul", { class: "list" }, data.map(make)) : empty(none));
const li = (title, detail, ...controls) => h("li", {}, h("div", {}, h("h3", {}, title), detail && h("p", { class: "hint" }, detail)), h("div", { class: "row" }, controls));
let ids = 0;
function field(label, name, props = {}, hint) {
  const id = `f${++ids}`, { options, tag, ...rest } = props;
  const input = options ? h("select", { id, name }, options.map(([v, t]) => h("option", { value: v, selected: v === rest.value }, t))) : h(tag || "input", { id, name, ...rest });
  return h("div", {}, h("label", { htmlFor: id }, label), input, hint && h("p", { class: "hint" }, hint));
}
function toggle(label, note, checked, onchange, name) {
  const id = `f${++ids}`;
  return h("div", { class: "switch" }, h("span", {}, h("label", { htmlFor: id }, label), note && h("small", {}, note)), h("input", { id, name: name || "", type: "checkbox", checked, onchange: (e) => onchange && onchange(e.target.checked) }));
}
function form(submit, onsubmit, ...kids) {
  return h("form", { class: "form", onsubmit: async (e) => {
    e.preventDefault();
    const button = e.target.querySelector(".primary");
    button.disabled = true;
    try { await onsubmit(Object.fromEntries(new FormData(e.target)), e.target); } finally { button.disabled = false; }
  } }, ...kids, h("div", { class: "row" }, h("button", { class: "primary" }, submit)));
}
const remove = (label, path, options = { method: "DELETE" }) => h("button", { class: "plain", onclick: () => act(api(path, options), "Removed.") }, label);
const when = (iso) => new Date(iso).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const STEP = { running: "Working", ok: "Done", error: "Failed", pending: "Needs approval", dry_run: "Test only", rejected: "Rejected", expired: "Expired" };
function logItem(i) {
  if (i.type === "learned") return h("div", { class: "event" }, `Learned: ${i.text}`);
  if (i.type === "tool") return h("div", { class: `event step ${i.status}` }, h("span", {}, i.detail || i.name.replaceAll("_", " ")), h("b", {}, STEP[i.status] || i.status));
  if (i.source === "approval" && i.text.includes("\n")) {   // output of an approved step: one line, the rest on request
    const [first, ...more] = i.text.split("\n");
    return h("details", { class: "event" }, h("summary", {}, inline(first)), diffBlock(more.join("\n")));
  }
  return i.speaker === "user" ? h("div", { class: "msg user" }, i.text) : h("div", { class: "msg rose" }, rich(i.text));
}
function renderLog() {
  place();
  const log = $("log");
  if (!log) return;
  log.parentElement.classList.toggle("empty", !items.length && !draft);
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 140;
  log.replaceChildren(...items.map(logItem),
    ...(draft ? [h("div", { class: "msg rose" }, rich(draft))] : []));
  if (follow) log.scrollTop = log.scrollHeight;
}

const RUN = { running: "Working", waiting: "Needs approval", done: "Done", failed: "Failed", stopped: "Stopped" };
const took = (s) => (s < 1 ? `${Math.round(s * 1000)} ms` : s < 90 ? `${s.toFixed(1)} s` : `${Math.round(s / 60)} min`);
const tone = (status) => ({ done: "good", success: "good", failed: "bad", error: "bad" }[status] || "");
function runList(runs, none = "Nothing yet. Each request you make shows up here with the steps ROSE took.") {
  return rows(runs, (r) => h("li", {}, h("details", { class: "run" },
    h("summary", {}, r.request.slice(0, 140), h("span", { class: "hint" }, ` ${when(r.started * 1000)}, ${took(r.seconds)}${r.source === "schedule" ? ", scheduled" : ""}`)),
    r.skill && h("p", { class: "hint" }, `Followed the skill: ${r.skill.replaceAll("-", " ")}`),
    r.steps.length ? h("ol", {}, r.steps.map((s) => h("li", {}, h("details", {},
      h("summary", {}, s.tool_name.replaceAll("_", " "), h("span", { class: tone(s.status) }, s.status === "error" ? " failed" : " done"), h("span", { class: "hint" }, ` ${took(s.latency_ms / 1000)}`)),
      h("pre", {}, `${JSON.stringify(s.parameters, null, 2)}\n\n${s.result}`))))) : h("p", { class: "hint" }, "No tools were needed."),
    r.reply && h("div", {}, rich(r.reply))), h("span", { class: tone(r.status) }, RUN[r.status] || r.status)), none);
}
function chatList(chats, none = "No past conversations yet.") {
  return rows(chats, (c) => li(c.title, `${when(c.updated * 1000)}, ${c.messages} ${c.messages === 1 ? "message" : "messages"}`,
    c.current ? h("span", { class: "hint" }, "Open now") : h("button", { onclick: () => act(api(`/api/conversations/${c.id}/open`, { method: "POST" }), "Opened.", false).then(() => show("chat")) }, "Open"),
    h("button", { class: "plain", onclick: () => act(api(`/api/conversations/${c.id}/pin`, { body: { pinned: !c.pinned } }), c.pinned ? "Unpinned." : "Pinned. It won't be archived.") }, c.pinned ? "Unpin" : "Pin"),
    remove("Delete", `/api/conversations/${c.id}`)), none);
}
function archiveList(data, none = "Nothing archived yet.") {
  return h("div", {}, data.archive?.problems.map((p) => h("p", { class: "bad" }, p)),
    rows(data.archived, (c) => h("li", {}, h("div", {}, h("h3", {}, c.title), h("p", { class: "hint" }, `${new Date(c.updated * 1000).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })}, ${c.messages} ${c.messages === 1 ? "message" : "messages"}`),
      h("details", {}, h("summary", {}, "Where it stopped"), h("pre", {}, c.handoff))),
      h("div", { class: "row" }, h("button", { onclick: () => act(api(`/api/archives/${c.id}/restore`, { method: "POST" }), "Restored.", false).then((r) => r.ok !== false && show("chat")) }, "Restore"),
        remove("Delete", `/api/archives/${c.id}`))), none));
}

const IDEAS = ["Build me a snake game in Python", "Write a cover letter with me", "Research the best budget laptops", "Plan my day"];
const views = {
  chat: { name: "Chat", wide: true, async draw() {
    const input = h("textarea", { id: "message", rows: 1, placeholder: "Ask or tell ROSE anything", "aria-label": "Message", oninput() { this.style.height = "auto"; this.style.height = `${this.scrollHeight}px`; sendButton(); } });
    const send = async (text) => {
      text = text.trim();
      if (!text) return;
      input.value = ""; input.style.height = "";
      setState("thinking");
      const res = await api("/api/command", { body: { text } });
      if (!res.ok) { toast(res.error); input.value = text; rest(); }
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(input.value); } });
    const picker = h("input", { type: "file", hidden: true, onchange: async () => {
      const data = new FormData(); data.append("file", picker.files[0]);
      toast("Adding the file…");
      const res = await api("/api/upload", { body: data });
      picker.value = "";
      if (res.ok) { input.value = `Use this file: ${res.path}\n${input.value}`; input.dispatchEvent(new Event("input")); input.focus(); toast(`Added ${res.name}. Say what to do with it.`); }
      else toast(res.error);
    } });
    return h("div", { class: "chat empty" },
      h("div", { class: "bloom" }, (rose.slot = roseCanvas()), h("h1", {}, "What should we make?"), h("p", { id: "status" }, engine?.needs_model ? "Needs a language model" : STATUS[rose.state]),
        engine?.needs_model ? modelSetup(async () => { await refreshEngine(); toast("The model is ready. Say hello."); void show("chat", false); })
          : h("div", { class: "ideas" }, IDEAS.map((t) => h("button", { onclick: () => send(t) }, t)))),
      h("div", { id: "log", class: "log", role: "log", "aria-live": "polite" }),
      h("form", { class: "composer", onsubmit: (e) => {
        e.preventDefault();
        if (!$("send").dataset.stop) { void send(input.value); return; }
        globalThis.speechSynthesis?.cancel();
        void api("/api/interrupt", { method: "POST" });
        $("status").textContent = "Stopping…";
      } },
        h("button", { type: "button", class: "plain", onclick: () => picker.click() }, "Add file"), picker, input,
        h("button", { type: "button", id: "dictate", title: "Speak and it is typed for you (Ctrl+M)", onclick: toggleDictation }, "Dictate"),
        h("button", { type: "button", id: "mic", title: "Have a spoken conversation", onclick: toggleMic }, "Talk"), h("button", { id: "send", class: "primary" }, "Send")),
      h("div", { class: "under" },
        h("button", { class: "plain", onclick: (e) => { const on = !speakReplies(); localStorage.setItem("rose_speak", on ? "1" : "0"); if (!on) speechSynthesis.cancel(); e.target.textContent = on ? "Reading replies aloud" : "Read replies aloud"; } }, speakReplies() ? "Reading replies aloud" : "Read replies aloud"),
        h("button", { class: "plain", onclick: () => act(api("/api/conversation/reset", { method: "POST" }), "Started a new conversation.", false) }, "New conversation"),
        h("button", { class: "plain", onclick: () => show("activity") }, "Past conversations")));
  }, after() { renderLog(); const l = $("log"); l.scrollTop = l.scrollHeight; micButtons(); sendButton(); } },

  approvals: { name: "Approvals", async draw() {
    const [now, past] = await Promise.all([api("/api/security/pending"), api("/api/security/audit")]);
    const decide = (id, choice) => act(api(`/api/security/${choice}`, { body: { action_id: id } }), choice === "approve" ? "Approved. Running now." : "Rejected. Nothing was changed.").then(refreshPending);
    const list = (now.pending || []).map((a) => h("article", { class: `approval t${a.tier}` },
      h("h2", {}, a.description), h("p", { class: "hint" }, a.tier === 3 ? "This can't be undone." : "This changes or sends something."),
      a.preview?.concern ? h("p", {}, a.preview.concern) : null,
      a.preview?.diff ? diffBlock(a.preview.diff) : h("details", {}, h("summary", {}, "Show details"), h("pre", {}, JSON.stringify(a.parameters, null, 2))),
      h("div", { class: "row" }, h("button", { class: "primary", onclick: () => decide(a.id, "approve") }, "Approve"), h("button", { onclick: () => decide(a.id, "reject") }, "Reject"))));
    const log = (past.log || []).filter((a) => a.tier >= 2 && a.status !== "approved" && a.status !== "pending").slice(0, 30);
    return page("Approvals", "ROSE asks before it sends, overwrites, deletes, runs code or spends. Requests expire after 15 minutes.",
      block(null, ...(list.length ? list : [empty("Nothing is waiting for you.")])),
      block("Earlier decisions", rows(log, (a) => li(a.description, when(a.logged_at || a.timestamp), h("span", { class: a.status === "executed" ? "good" : a.status === "failed" ? "bad" : "" }, { executed: "Done", failed: "Failed", rejected: "Rejected", expired: "Expired", dry_run: "Test only" }[a.status] || a.status)), "No decisions yet.")));
  } },

  code: { name: "Code", async draw() {
    const w = await api("/api/workspace"), viewer = h("div", { class: "viewer" }, empty("Pick a file to read it."));
    const open = async (path, button) => {
      const res = await api(`/api/workspace/file?path=${encodeURIComponent(path)}`);
      for (const b of button.closest("ul").querySelectorAll("[aria-current]")) b.removeAttribute("aria-current");
      button.setAttribute("aria-current", "true");
      viewer.replaceChildren(h("h2", {}, path), res.ok ? codeBlock(res.text) : h("p", { class: "bad" }, res.error));
    };
    return page("Code", "The folder ROSE writes and runs code in. Its coding tools only open files in here, and it asks before it changes a file or runs a command.",
      block(null, h("p", {}, h("code", {}, w.path)),
        h("details", {}, h("summary", {}, "Use another folder"), form("Use this folder", (v) => act(api("/api/workspace", { body: v }), "ROSE now works in that folder."), field("Folder", "path", { required: true }, "Full path on the computer running ROSE. Pick one project, not your whole home folder.")))),
      w.files?.length ? h("div", { class: "files" }, h("ul", {}, w.files.map((f) => h("li", {}, h("button", { onclick: (e) => open(f, e.target) }, f)))), viewer) : empty("No files yet. Ask ROSE in chat to build something, for example: make a tip calculator web page."));
  } },

  skills: { name: "Skills", async draw() {
    const [data, learned] = await Promise.all([api("/api/skills"), api("/api/learning")]);
    const run = (s) => h("details", {}, h("summary", {}, "Run it"), form("Run", async (v, f) => {
      const params = Object.fromEntries(Object.entries(v).filter(([, x]) => x !== ""));
      const res = await api("/api/skills/execute", { body: { id: s.id, params } });
      f.querySelector("pre")?.remove();
      f.append(h("pre", {}, res.message || res.error));
      refreshPending();
    }, ...(s.params || []).map((p) => field(p.name.replaceAll("_", " "), p.name, { required: p.required }))));
    return page("Skills", "ROSE picks a skill by itself when your request matches. It also learns from you as you work together.",
      block("What it has learned about working with you",
        rows(learned.lessons, (l) => li(l.text, when(l.created), remove("Forget", `/api/learning/${l.id}`)), "Nothing yet. Correct ROSE or tell it how you like things, and it will remember here."),
        h("details", {}, h("summary", {}, "Teach it a rule"), form("Teach", (v) => act(api("/api/learning", { body: v }), "Learned."), field("Rule", "text", { required: true, placeholder: "Always answer in metric units" })))),
      block("Know-how", h("p", { class: "hint" }, "Step-by-step instructions, in the open SKILL.md format."),
        rows(data.agent_skills, (s) => h("li", {}, h("div", {}, h("h3", {}, s.name.replaceAll("-", " ")), h("p", { class: "hint" }, s.description), s.usage && h("p", { class: "hint" }, `Used ${s.usage.uses} ${s.usage.uses === 1 ? "time" : "times"}, last on ${when(s.usage.last_used * 1000)}`), h("details", {}, h("summary", {}, "Read it"), h("pre", {}, s.body))),
          s.origin === "learned" ? remove("Delete", `/api/agent-skills/${s.name}`) : null), "No skills found."),
        h("details", {}, h("summary", {}, "Write a new skill"), form("Save skill", (v) => act(api("/api/agent-skills", { body: v }), "Skill saved."),
          field("Name", "name", { required: true, placeholder: "weekly-report" }), field("When to use it", "description", { required: true, placeholder: "Write my weekly report. Use when I ask for a status update." }),
          field("Steps", "instructions", { tag: "textarea", required: true })))),
      block("Code skills", rows(data.skills, (s) => h("li", {}, h("div", {}, h("h3", {}, s.name), h("p", { class: "hint" }, s.description), run(s)),
          h("input", { type: "checkbox", checked: s.enabled, "aria-label": `Use ${s.name}`, onchange: (e) => act(api("/api/skills/toggle", { body: { id: s.id, enabled: e.target.checked } }), "Saved.", false) })), "No code skills installed."),
        h("details", {}, h("summary", {}, "Have ROSE write one"), form("Write and test it", (v) => act(api("/api/skills/learn", { body: v }), "Waiting for your approval.").then(refreshPending),
          field("Name", "task_name", { required: true }), field("What it should do", "task_description", { tag: "textarea", required: true }, "ROSE researches it, writes Python and tests it. You approve before anything runs."))),
        h("details", {}, h("summary", {}, "Install from a link or file"), form("Install", (v) => act(api("/api/skills/install", { body: v }), "Waiting for your approval.").then(refreshPending), field("Link or path to a .py file", "source", { required: true }, "Only install code you trust.")))));
  } },

  automations: { name: "Automations", async draw() {
    const [t, m] = await Promise.all([api("/api/scheduler/tasks"), api("/api/monitors")]);
    const cron = (v) => {
      const m = v.match(/^(\d+) (\d+) \* \* (\S+)$/), day = m && DAYS.find(([d]) => d === m[3]);
      return day ? `${day[1]} at ${m[2].padStart(2, "0")}:${m[1].padStart(2, "0")}` : `Schedule ${v}`;
    };
    const plain = (x) => x.schedule_type === "cron" ? cron(x.schedule_value) : x.schedule_type === "once" ? "Once" : x.schedule_type === "idle" ? "When you're away" : `Every ${x.schedule_value >= 3600 ? `${+(x.schedule_value / 3600).toFixed(1)} hours` : `${+(x.schedule_value / 60).toFixed(1)} minutes`}`;
    const DAYS = [["*", "Every day"], ["1-5", "Weekdays"], ["0,6", "Weekends"], ...["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"].map((d, i) => [String(i), `Every ${d}`]), ["once", "Only once"], ["idle", "Once, when I'm away from the computer"]];
    const time = field("Time", "time", { type: "time", value: "08:30", required: true });
    const repeat = field("Repeat", "days", { options: DAYS, value: "*" }, "For long jobs, choose “when I'm away”. ROSE starts after 10 minutes without anyone at the computer, if it is plugged in and not busy.");
    repeat.addEventListener("change", (e) => { time.hidden = time.querySelector("input").disabled = e.target.value === "idle"; });
    return page("Automations", "Things ROSE does on its own while it is running. Steps that need approval still wait for you.",
      block("Scheduled", rows(t.tasks, (x) => li(x.prompt, plain(x) + (x.enabled && x.next_run ? `. Next: ${when(x.next_run * 1000)}` : x.schedule_type !== "idle" ? ". Off" : x.enabled ? ". Waiting" : x.last_run ? `. Started ${when(x.last_run)}` : ". Off"),
          h("input", { type: "checkbox", checked: x.enabled, "aria-label": "On", onchange: (e) => act(api(`/api/scheduler/tasks/${x.id}/toggle`, { body: { enabled: e.target.checked } }), "Saved.") }), remove("Delete", `/api/scheduler/tasks/${x.id}`)), "Nothing scheduled. Add your first one below."),
        form("Schedule it", (v) => {
          if (v.days === "idle") return act(api("/api/scheduler/tasks", { body: { prompt: v.prompt, schedule_type: "idle" } }), "Queued.");
          const [hh, mm] = v.time.split(":").map(Number);
          const next = new Date(); next.setHours(hh, mm, 0, 0); if (next <= new Date()) next.setDate(next.getDate() + 1);
          const local = new Date(next - next.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
          return act(api("/api/scheduler/tasks", { body: { prompt: v.prompt, ...(v.days === "once" ? { schedule_type: "once", schedule_value: local } : { schedule_type: "cron", schedule_value: `${mm} ${hh} * * ${v.days}` }) } }), "Scheduled.");
        }, field("What should ROSE do?", "prompt", { required: true, placeholder: "Give me my morning briefing" }), time, repeat)),
      block("Topics to watch", h("p", { class: "hint" }, "Checked once a day. ROSE tells you when there is a new headline."),
        rows(m.monitors, (x) => li(x, null, h("button", { class: "plain", onclick: () => act(api("/api/monitors", { body: { action: "remove", topic: x } }), "Removed.") }, "Stop")), "Not watching anything."),
        form("Watch it", (v) => act(api("/api/monitors", { body: { action: "add", ...v } }), "Watching."), field("Topic", "topic", { required: true, placeholder: "James Webb telescope" }))));
  } },

  memory: { name: "Memory", async draw() {
    const [m, k] = await Promise.all([api("/api/memory"), api("/api/knowledge")]);
    const facts = Object.entries(m.memory || {}).flatMap(([c, e]) => c === "sessions" || typeof e !== "object" ? [] : Object.entries(e).map(([key, v]) => ({ c, key, value: v?.value ?? String(v) })));
    const found = h("div", { class: "block" });
    const CATS = ["notes", "identity", "preferences", "projects", "relationships", "wishes"].map((c) => [c, c[0].toUpperCase() + c.slice(1)]);
    return page("Memory", "What ROSE knows about you and your documents. It stays on this computer.",
      block("About you", rows(facts, (f) => li(f.key.replaceAll("_", " "), f.value, remove("Forget", `/api/memory/${f.c}/${encodeURIComponent(f.key)}`)), "Nothing saved yet. Tell ROSE about yourself in chat, or add a fact here."),
        h("details", {}, h("summary", {}, "Add a fact"), form("Remember it", (v) => act(api("/api/memory", { body: v }), "Remembered."), field("Kind", "category", { options: CATS, value: "notes" }), field("Name", "key", { required: true, placeholder: "favourite tea" }), field("Value", "value", { required: true })))),
      block("Your documents", form("Search", async (v) => {
          const r = await api(`/api/knowledge?q=${encodeURIComponent(v.q)}`);
          found.replaceChildren(...(r.results?.length ? r.results.map((x) => h("article", {}, h("h3", {}, x.source), h("p", {}, x.content.slice(0, 500)))) : [empty("Nothing matches.")]));
        }, field("Search your documents", "q", { required: true, type: "search" })), found,
        rows(k.sources, (s) => li(s.source, `${s.chunks} passages`, h("button", { class: "plain", onclick: () => act(api("/api/knowledge/remove", { body: { source: s.source } }), "Removed.") }, "Remove")), "No documents yet. Add a file or folder so ROSE can answer from it."),
        form("Add documents", (v) => act(api("/api/knowledge", { body: v }), (r) => `Added ${r.files} files.`), field("File or folder", "path", { required: true }, "Full path on the computer running ROSE. Text, PDF, Word and code files work. ROSE keeps a searchable copy; files with passwords or keys in the name are skipped."))));
  } },

  study: { name: "Study", async draw() {
    const d = await api("/api/study"), card = d.card, due = (d.decks || []).reduce((n, x) => n + x.due, 0);
    const grade = (g) => api("/api/study/answer", { body: { card: card.id, grade: g } }).then((r) => { if (r.ok === false) toast(r.error); void show("study", false); });
    const answer = card && h("div", { class: "block", hidden: true }, h("p", { class: "answer" }, card.answer), h("p", { class: "hint" }, "How well did you know it?"),
      h("div", { class: "row" }, [["again", "Not yet"], ["hard", "Hardly"], ["good", "Yes"], ["easy", "Easily"]].map(([g, t]) => h("button", { onclick: () => grade(g) }, t))));
    const reveal = card && h("button", { class: "primary", onclick: () => { answer.hidden = false; reveal.hidden = true; answer.querySelector("button").focus(); } }, "Show the answer");
    const upcoming = (d.decks || []).map((x) => x.next_due).sort((a, b) => a - b)[0];
    return page("Study", "Questions from your own notes. Each one comes back just before you would forget it.",
      card ? block(`${due} to go`, h("article", { class: "approval" }, h("p", { class: "hint" }, card.deck), h("h2", {}, card.question), h("div", {}, reveal), answer))
        : block(null, empty(d.decks?.length ? `All done for now. The next card is due ${when(upcoming * 1000)}.` : "No cards yet. Make some below.")),
      block("Make cards", form("Make cards", async (v) => { toast("Writing questions. This can take a minute."); await act(api("/api/study/make", { body: { ...v, count: Number(v.count) } }), "The cards are ready."); },
        field("Topic", "topic", { placeholder: "Photosynthesis" }, "ROSE looks for it in the documents you added on the Memory page. Without any, it uses general knowledge."),
        field("Or one file", "path", {}, "Full path of a PDF, Word or text file on the computer running ROSE."),
        field("How many", "count", { type: "number", min: 1, max: 20, value: 8 }))),
      block("Topics", rows(d.decks, (x) => li(x.deck, `${x.cards} cards, ${x.due} due`, remove("Delete", `/api/study?deck=${encodeURIComponent(x.deck)}`)), "Nothing here yet.")));
  } },

  meetings: { name: "Meetings", async draw() {
    const d = await api("/api/meetings"), text = h("div", {});
    const open = async (name) => { const r = await api(`/api/meetings/text?name=${encodeURIComponent(name)}`); text.replaceChildren(...(r.ok ? rich(r.text) : [empty(r.error)])); text.scrollIntoView({ block: "nearest" }); };
    return page("Meetings", "ROSE records with the microphone of the computer it runs on, writes down what was said and sums it up. Nothing leaves that computer unless you use a cloud model. The recording is deleted once the notes are saved.",
      block(null, d.recording ? h("div", { class: "row" }, h("button", { class: "primary", onclick: stopMeeting }, "Stop and write it down"), h("span", { class: "hint" }, `Recording since ${when(d.started * 1000)}`))
        : d.busy ? empty("Writing down the last meeting. This page updates when it is ready.")
        : form("Start recording", (v) => act(api("/api/meetings/start", { body: v }), "Waiting for your approval.").then(refreshPending),
          field("What is it about?", "title", { placeholder: "Project review" }, "Tell everyone first. People on a call are only heard when their voice comes out of the speakers."))),
      block("Notes", rows(d.meetings, (m) => li(m.name, when(m.saved * 1000), h("button", { onclick: () => open(m.name) }, "Read"), remove("Delete", `/api/meetings?name=${encodeURIComponent(m.name)}`)), "No meetings yet."), text));
  } },

  connections: { name: "Connections", async draw() {
    const d = await api("/api/connectors");
    return page("Connections", "Accounts ROSE can read from. Passwords and tokens are saved on this computer only.",
      block(null, h("ul", { class: "list" }, (d.connectors || []).map((c) => {
        const out = h("div");
        return h("li", {}, h("div", {}, h("h3", {}, c.name), h("p", { class: "hint" }, c.description),
          h("details", {}, h("summary", {}, c.connected ? "Change settings" : "Connect"), form("Save", (v) => act(api(`/api/connectors/${c.id}/config`, { body: v }), `${c.name} saved.`),
            ...c.fields.map((f) => field(f.label, f.key, { value: c.config[f.key] || "", type: f.secret ? "password" : "text", required: f.required, autocomplete: "off" }, f.hint)))), out),
          h("div", { class: "row" }, c.connected && h("button", { onclick: async () => {
            out.replaceChildren(empty("Checking…"));
            const r = await api(`/api/connectors/${c.id}/items`);
            out.replaceChildren(r.ok ? rows(r.items.slice(0, 5), (i) => li(i.title, [i.summary, i.published].filter(Boolean).join(", ")), "It works, but there is nothing to show.") : h("p", { class: "bad" }, r.error));
          } }, "Check"), c.connected && remove("Disconnect", `/api/connectors/${c.id}/disconnect`, { method: "POST" })));
      }))),
      block("Tool servers", h("p", { class: "hint" }, "Programs that give ROSE extra tools through the Model Context Protocol. Each tool call needs your approval."),
        rows(d.mcp, (s) => li(s.name, [s.command, ...s.args].join(" "), h("span", {}, s.status === "running" ? "Running" : "Starts when needed"), remove("Remove", `/api/mcp/${encodeURIComponent(s.name)}`)), "No tool servers yet."),
        form("Add server", (v) => act(api("/api/mcp", { body: v }), "Waiting for your approval.").then(refreshPending), field("Name", "name", { required: true }), field("Command", "command", { required: true, placeholder: "npx -y @modelcontextprotocol/server-everything" }, "This runs a program on your computer. Only add servers you trust."))));
  } },

  home: { name: "Home", async draw() {
    const d = await api("/api/home");
    if (!d.ok) return page("Home", null, block(null, empty(d.error), h("div", {}, h("button", { class: "primary", onclick: () => show("connections") }, "Open connections"))));
    const send = (action, e, value) => act(api("/api/home", { body: { action, entity: e.entity, ...(value === undefined ? {} : { value }) } }), "Done.").then(refreshPending);
    const control = (e) => ({ lock: () => h("button", { onclick: () => send(e.state === "locked" ? "unlock" : "lock", e) }, e.state === "locked" ? "Unlock" : "Lock"),
      cover: () => h("button", { onclick: () => send(e.state === "open" ? "close" : "open", e) }, e.state === "open" ? "Close" : "Open"),
      scene: () => h("button", { onclick: () => send("on", e) }, "Start") }[e.domain]
      || (["light", "switch", "fan", "input_boolean", "humidifier", "media_player"].includes(e.domain) ? () => h("input", { type: "checkbox", checked: !["off", "unavailable", "standby"].includes(e.state), "aria-label": `Turn ${e.name} on or off`, onchange: (x) => send(x.target.checked ? "on" : "off", e) }) : () => null))();
    const group = (title, domains) => { const list = d.entities.filter((e) => domains.includes(e.domain)); return list.length ? block(title, rows(list, (e) => li(e.name, e.state, control(e)))) : null; };
    return page("Home", "Locks, garage doors and alarms ask for approval before they change.", ...[
      group("Lights and switches", ["light", "switch", "fan", "input_boolean"]), group("Scenes", ["scene"]), group("Climate", ["climate", "humidifier"]),
      group("Doors and security", ["lock", "cover", "alarm_control_panel"]), group("Media", ["media_player"]), group("Sensors", ["sensor", "binary_sensor"])].filter(Boolean));
  } },

  activity: { name: "Activity", async draw() {
    const [o, t, l, a, c] = await Promise.all([api("/api/overview"), api("/api/model_telemetry"), api("/api/learning"), api("/api/activity"), api("/api/conversations")]);
    const runs = h("div", {}, runList(a.runs)), chats = h("div", {}, chatList(c.conversations)), archived = h("div", {}, archiveList(c)), log = h("pre", { class: "applog" });
    const loadLog = async () => { log.textContent = (await api("/api/logs")).lines?.join("\n") || "Nothing logged yet."; log.scrollTop = log.scrollHeight; };
    const search = h("input", { type: "search", placeholder: "Search what was said", "aria-label": "Search past conversations", oninput: async () => {
      const q = search.value, found = await api(`/api/conversations?q=${encodeURIComponent(q)}`);
      if (q !== search.value) return;
      chats.replaceChildren(chatList(found.conversations, "No conversation mentions that."));
      archived.replaceChildren(archiveList(found, "No archived chat mentions that."));
    } });
    const local = t.local_panel || {}, cloud = t.api_panel || {};
    return page("Activity", "What ROSE has been doing and how the computer is holding up. It all stays on this computer.",
      block("Requests", h("div", { class: "row" },
          h("label", { class: "switch" }, h("input", { type: "checkbox", onchange: async (e) => runs.replaceChildren(runList((await api(`/api/activity?problems=${e.target.checked}`)).runs, "No problems found.")) }), "Only show problems"),
          remove("Clear requests", "/api/activity")), runs),
      block("Past conversations", search, chats,
        h("h3", {}, "Archived"), h("p", { class: "hint" }, `After ${c.chat_days} days without use, a chat moves here. ROSE keeps a full copy, checks it, and only then takes the chat off the list above. Pinned chats stay.`),
        h("details", {}, h("summary", {}, "Change how long"), form("Save", (v) => act(api("/api/settings", { body: { chat_days: Number(v.chat_days) } }), "Saved."), field("Days without use", "chat_days", { type: "number", min: 8, max: 3650, value: c.chat_days, required: true }))), archived),
      block("This computer", h("table", {}, h("tbody", {}, [["Processor", o.cpu], ["Memory", o.ram], ["Disk", o.disk]].map(([n, v]) => h("tr", {}, h("td", {}, n), h("td", {}, v === undefined ? "Unknown" : `${Math.round(v)}%`)))))),
      block("Language model", h("table", {}, h("thead", {}, h("tr", {}, ["Where", "Requests", "Words in (tokens)", "Words out (tokens)"].map((x) => h("th", {}, x)))),
        h("tbody", {}, [["On this computer", local], ["Cloud", cloud]].map(([n, p]) => h("tr", {}, h("td", {}, n), [p.requests, p.input, p.output].map((x) => h("td", {}, (x || 0).toLocaleString()))))))),
      block("Last 7 days", a.report?.jobs.length ? h("table", {}, h("thead", {}, h("tr", {}, ["What", "Where", "Requests", "Failed", "Time"].map((x) => h("th", {}, x)))),
        h("tbody", {}, a.report.jobs.map((j) => h("tr", {}, h("td", {}, { user: "Asked by you", voice: "Asked by you", schedule: "Scheduled", system: "Started by ROSE" }[j.source] || j.source), h("td", {}, j.engine || "Not recorded"), h("td", {}, j.requests), h("td", { class: j.failed ? "bad" : "" }, j.failed), h("td", {}, took(j.seconds)))))) : empty("Nothing ran in the last week.")),
      block("Tools", l.tools?.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Tool", "Used", "Failed", "Average time"].map((x) => h("th", {}, x)))), h("tbody", {}, l.tools.map((x) => h("tr", {}, h("td", {}, x.tool.replaceAll("_", " ")), h("td", {}, x.calls), h("td", { class: x.failures ? "bad" : "" }, x.failures), h("td", {}, took(x.average_ms / 1000)))))) : empty("No tools used yet.")),
      block("App log", h("details", { ontoggle: (e) => { if (e.target.open) void loadLog(); } }, h("summary", {}, "Show the last 200 lines"), log)));
  } },

  settings: { name: "Settings", async draw() {
    const [s, o, away, group, parts] = await Promise.all([api("/api/settings"), api("/api/overview"), api("/api/away"), api("/api/cluster"), api("/api/extras")]);
    const theme = localStorage.getItem("rose_theme") || "dark";
    const models = [...new Set([s.llm_model, ...(o.models || [])])].map((m) => [m, m]);
    return page("Settings", null,
      form("Save changes", async (v, f) => {
        for (const box of f.querySelectorAll("input[type=checkbox]")) v[box.name] = box.checked;
        await act(api("/api/settings", { body: v }), (r) => r.restart ? "Saved. Restart ROSE to use the new engine or voice." : "Changes saved.");
        refreshEngine();
      },
        h("h2", {}, "You"), field("Your name", "user_name", { value: s.user_name }), field("Assistant's name", "assistant_name", { value: s.assistant_name }), field("City", "city", { value: s.city }, "Used for the weather in your briefing."),
        h("h2", {}, "Engine"), field("Where ROSE thinks", "mode", { options: [["local", "On this computer (private)"], ["gemini", "Google Gemini (cloud)"]], value: s.mode }, "Gemini mode sends your voice and requests to Google."),
        field("Gemini API key", "gemini_api_key", { type: "password", autocomplete: "off", placeholder: s.gemini_key_set ? "Saved. Leave empty to keep it" : "" }),
        field("Local model", "llm_model", o.models?.length ? { options: models, value: s.llm_model } : { value: s.llm_model }, o.model_online ? "Larger models follow skills and use tools more reliably." : "The model server isn't running. See Models on this computer, below."),
        toggle("Think before answering", "Better on hard problems, but much slower. Only for models that can.", s.llm_thinking, null, "llm_thinking"),
        field("Free the graphics card", "llm_keep_minutes", { options: [["0", "Never, for the quickest answers"], ["5", "After 5 quiet minutes"], ["15", "After 15 quiet minutes"], ["60", "After an hour"]], value: String(s.llm_keep_minutes) }, "The model takes several gigabytes, even after ROSE is closed. Free it if you also play games or render video. The next answer then takes longer."),
        field("Model server", "llm_provider", { options: [["ollama", "Ollama"], ["openai", "LM Studio, Jan or another OpenAI-style server"]], value: s.llm_provider }), field("Server address", "llm_url", { value: s.llm_url }, "A hosted OpenAI-style service works too. Your requests then leave this computer."),
        field("Key for that service", "llm_api_key", { type: "password", autocomplete: "off", placeholder: s.llm_key_set ? "Saved. Leave empty to keep it" : "" }, "Only for hosted services. Not needed for Ollama."),
        h("h2", {}, "Voice"), field("Speaking voice", "tts_engine", { options: [["kokoro", "Natural voice (private)"], ["edgetts", "Microsoft Edge (online)"], ["xtts", "My cloned voice (private)"], ["off", "Off"]], value: s.tts_engine }),
        field("Which natural voice", "kokoro_voice", { options: [["af_heart", "Heart, woman, American"], ["bf_emma", "Emma, woman, British"], ["am_michael", "Michael, man, American"], ["bm_george", "George, man, British"]], value: s.kokoro_voice }, parts.extras.find((x) => x.id === "speech")?.added ? "Hindi and Hinglish are read by a matching Hindi voice." : "Add Natural voice under Extra parts first."),
        field("Languages you speak", "stt_language", { options: [["", "Find out each time"], ["en", "English"], ["hi", "Hindi"], ["en+hi", "English, Hindi and Hinglish"]], value: s.stt_language }),
        field("Speech recognition", "stt_model", { options: [["tiny", "Tiny, fastest"], ["base", "Base"], ["small", "Small"], ["medium", "Medium"], ["large-v3", "Large, most accurate"]], value: s.stt_model }),
        toggle("Wait for a wake phrase", `Only respond after “${s.wake_phrase}”.`, s.wake_word_enabled, null, "wake_word_enabled"),
        h("h2", {}, "Behaviour"), toggle("Learn from me", "Remember corrections and suggest new skills.", s.learning_enabled, null, "learning_enabled"),
        toggle("Start with this computer", "ROSE opens when you sign in.", s.autostart, null, "autostart"), toggle("Morning briefing", "When ROSE starts.", s.morning_brief_enabled, null, "morning_brief_enabled"), toggle("Look for new versions", "Asks GitHub once a day. Nothing about you is sent.", s.update_check, null, "update_check"), toggle("Speak up now and then", "A short check-in after a long silence.", s.proactive_enabled, null, "proactive_enabled"),
        field("Quiet from", "quiet_from", { type: "time", value: s.quiet_from }, "In quiet hours ROSE holds headlines and check-ins, and doesn't read warnings aloud. Leave both empty to turn this off."), field("Quiet until", "quiet_to", { type: "time", value: s.quiet_to })),
      s.mode === "local" && s.llm_provider === "ollama" && block("Models on this computer", modelSetup(() => { void refreshEngine(); void show("settings", false); })),
      block("Appearance", h("div", { class: "form" }, h("div", {}, h("label", { htmlFor: "theme" }, "Theme"), h("select", { id: "theme", onchange: (e) => { localStorage.setItem("rose_theme", e.target.value); applyTheme(); } }, [["dark", "Dark"], ["light", "Light"], ["auto", "Match this device"]].map(([v, t]) => h("option", { value: v, selected: v === theme }, t)))))),
      extrasBlock(parts.extras), wakeBlock(s), cloneBlock(s), phonesBlock(s, away), clusterBlock(group), atHome && moveBlock(), appBlock());
  } },
};

let current = "chat";
function engineLabel() {
  if (!engine || engine.ok === false) return [];
  if (engine.mode === "gemini") return [h("b", {}, "Using Google Gemini"), "Requests go to the cloud"];
  if (!engine.model_online) return [h("b", {}, "Model not running"), "See Settings"];
  return [h("b", {}, engine.cloud ? "Using a hosted model" : "Private, on this computer"), engine.cloud ? `${engine.model}. Requests go to the cloud` : engine.model];
}
function drawNav() {
  $("nav").replaceChildren(brand, ...Object.entries(views).map(([id, v]) => h("button", { onclick: () => show(id), ...(id === current ? { "aria-current": "page" } : {}) }, v.name, id === "approvals" && pending.length ? h("span", { class: "count" }, pending.length) : null)),
    h("p", { class: "engine" }, engine?.update?.count ? h("button", { class: "update", onclick: () => void show("settings").then(() => $("itself")?.scrollIntoView()) }, engine.update.version ? `Get ROSE ${engine.update.version}` : "Update available") : null, ...engineLabel()));
}
async function show(id, move = true) {
  if (!views[id]) id = "chat";
  current = id;
  if (move && location.hash !== `#${id}`) history.pushState(null, "", `#${id}`);
  drawNav();
  const el = await views[id].draw();
  if (current !== id) return;
  $("view").classList.toggle("wide", !!views[id].wide);
  const top = $("view").scrollTop;
  $("view").replaceChildren(el);
  $("view").scrollTop = move ? 0 : top;
  views[id].after?.();
  place();
  if (move && !reduced) el.animate([{ transform: "perspective(70rem) rotateX(7deg) translate3d(0,1.6rem,-7rem)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 420, easing: "cubic-bezier(.2,.8,.2,1)" });
  if (reduced) requestAnimationFrame(animate);
  if (move) $("view").focus({ preventScroll: true });
  if (move) refreshPending();
}
function applyTheme() {
  const t = localStorage.getItem("rose_theme");
  if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t === "light" ? "light" : "dark";
  scene?.theme();
}

const brand = h("div", { class: "brand" }, roseCanvas(), "ROSE");
applyTheme();
addEventListener("popstate", () => void show(location.hash.slice(1), false));
matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => scene?.theme());
(async () => {
  if (!token && !(await resume())) return;
  drawNav();
  requestAnimationFrame(animate);
  connect();
  void start3d();
  await show(location.hash.slice(1) || "chat", false);
  setInterval(refreshEngine, 60000);
  navigator.serviceWorker?.register("/sw.js").catch(() => {});
})();
