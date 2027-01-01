// Glide on the iPhone: the PC's screen, Glide's answers, and the button to talk. The same as the Android app (MainActivity.java, ScreenView.java), as a web app.
import { Gestures, HOLD } from "./gestures.js";
import * as S from "./sound.js";

const $ = id => document.getElementById(id), now = () => performance.now();
const saved = { get: k => localStorage.getItem("glide." + k), set: (k, v) => localStorage.setItem("glide." + k, v), drop: k => localStorage.removeItem("glide." + k), on: k => localStorage.getItem("glide." + k) === "1" };
const show = (e, on) => { e.hidden = !on; };

// -- pictures of the buttons ---------------------------------------------------------------
const ICONS = {
  keys: ["M5 6h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z", "M7 10h.01M10.3 10h.01M13.7 10h.01M17 10h.01M8.5 14.5h7"], touch: ["M12 9a3 3 0 1 0 .01 0z", "M12 4a8 8 0 1 0 .01 0z"],
  pointer: ["M6 3.5l12.5 8.3-5.6 1.2 3.2 6-2.6 1.3-3.1-6-4.2 3.9z"], stop: ["M8.5 6.5h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z"], more: ["M5 12h2M11 12h2M17 12h2"],
  sound: ["M4 9.5v5h3.5l4.5 4v-13l-4.5 4z", "M15.5 9.2a4 4 0 0 1 0 5.6M18.2 6.6a7.6 7.6 0 0 1 0 10.8"], off: ["M4 9.5v5h3.5l4.5 4v-13l-4.5 4z", "M16 9.5l5 5M21 9.5l-5 5"],
};
const NS = "http://www.w3.org/2000/svg";
function svg(tag, at, ...kids) { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); e.append(...kids); return e; }
const icon = n => svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, ...ICONS[n].map(d => svg("path", { d })));
function small(b, name, i) { b.replaceChildren(icon(i), name); }
small($("b-keys"), "Keys", "keys"); small($("b-stop"), "Stop", "stop"); small($("b-more"), "More", "more");

// -- small things on the screen ----------------------------------------------------------------
let hintT;
function hint(s) { $("hint").textContent = s; show($("hint"), true); clearTimeout(hintT); hintT = setTimeout(() => show($("hint"), false), 2600); }
let waiting = "", tidyT;            // yesno or text: Glide asked something
/** The card over the picture. Nothing in it: put it away. */
function say(words, answer) {
  $("words").textContent = words; $("answer").textContent = answer; show($("yesno"), waiting === "yesno"); show($("card"), words || answer); $("card").scrollTop = 0; clearTimeout(tidyT);
}
const tidy = ms => { clearTimeout(tidyT); tidyT = setTimeout(() => { if (!$("answer").textContent && !mic.on) say("", ""); }, ms); };
$("card").onclick = e => { if (!waiting && !getSelection().toString() && e.target.tagName !== "BUTTON") say("", ""); };
$("yes").onclick = () => reply(true); $("no").onclick = () => reply(false);
function reply(v) { if (!linked()) return; send({ t: "reply", v }); asks(""); say("", ""); }
/** What Glide waits for. For words, the line to answer in is opened. */
function asks(kind) { waiting = kind; const text = kind === "text"; $("line").placeholder = text ? "Your answer" : "Type here"; $("ask").textContent = text ? "Send answer" : "Tell Glide"; if (text && $("keys").hidden) panel(true); }

// -- the connection ---------------------------------------------------------------------------------
// Each message: 1 byte kind (J: json, V: picture, A: microphone, S: sound of the PC), then the content. See glide/web.py.
let link = null, round = 0, dormant = false, wanted = false, waking = 0, title = "", doing = "idle";
const LONG = 90_000, sleep = ms => new Promise(r => setTimeout(r, ms));
class Refused extends Error { }
class Link {
  /** Opens it, sends the first message and gives back the connection; first(message) decides about the answers until it returns true. */
  static open(hello, first) {
    return new Promise((yes, no) => {
      const l = new Link(), w = l.w = new WebSocket(location.origin.replace(/^http/, "ws") + "/link"); w.binaryType = "arraybuffer"; let in_ = false, chain = Promise.resolve();
      const t = setTimeout(() => { no(new Error("too slow")); w.close(); }, 9000);
      w.onopen = () => { l.send(hello); l.pings = setInterval(() => { if (now() - l.heard > 10_000) l.close(); else l.send({ t: "ping" }); }, 3000); };
      w.onmessage = e => {
        l.heard = now(); const b = new Uint8Array(e.data), kind = String.fromCharCode(b[0]), m = kind === "J" ? JSON.parse(new TextDecoder().decode(b.subarray(1))) : null;
        if (in_) return l.take?.(kind, m, b.subarray(1));
        chain = chain.then(async () => {
          if (in_) return l.take?.(kind, m, b.subarray(1));
          if (m?.t === "no") throw new Refused(m.why);
          if (await first(m)) { in_ = true; clearTimeout(t); l.hello = m; yes(l); }
        }).catch(x => { no(x); w.close(); });
      };
      w.onclose = () => { clearTimeout(t); clearInterval(l.pings); if (l.over) return; l.over = true; no(new Error("closed")); l.closed?.(); };
    });
  }
  heard = now(); over = false;
  put(kind, data) { if (this.w.readyState !== 1) return; if (this.w.bufferedAmount > 1_000_000) return this.close(); const b = new Uint8Array(data.byteLength + 1); b[0] = kind.charCodeAt(0); b.set(new Uint8Array(data.buffer ?? data, data.byteOffset ?? 0, data.byteLength), 1); this.w.send(b); }
  send(m) { this.put("J", new TextEncoder().encode(JSON.stringify(m))); }
  /** At once: a dead line would take a minute to say goodbye. */
  close() { this.w.close(); this.w.onclose?.(); }
}
const send = m => link?.send(m);
/** Nothing that is pressed may just vanish. */
function linked() { if (link && !dormant) return true; hint("Not connected to the PC yet"); return false; }
const pcName = () => saved.get("pc") || "PC";

const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
/** Shows that we know the code, without sending it; and the PC shows the same. */
async function sign(code, who, nonce) {
  const text = s => new TextEncoder().encode(s), k = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: text("glide-pair"), iterations: 200000 }, await crypto.subtle.importKey("raw", text(code), "PBKDF2", false, ["deriveBits"]), 256);
  return hex(await crypto.subtle.sign("HMAC", await crypto.subtle.importKey("raw", k, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]), text(`${who}|${location.origin}|${nonce}`)));
}
async function pair() {
  const code = $("code").value.toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (code.length !== 8) { $("door-note").textContent = "The code has 8 letters and numbers"; return; }
  const me = round, go = $("door-go"); go.disabled = true; go.textContent = "Connecting"; $("door-note").textContent = ""; $("code").blur();
  try {
    const nonce = hex(crypto.getRandomValues(new Uint8Array(16))), proof = await sign(code, "phone", nonce);
    let got; const l = await Link.open({ t: "pair", name: /iPad/.test(navigator.userAgent) || navigator.maxTouchPoints > 1 && /Mac/.test(navigator.userAgent) ? "iPad" : "iPhone", nonce, proof }, async m => {
      if (m?.t === "paired") { if (await sign(code, "pc", nonce) !== m.proof) throw new Refused("fake"); got = m; }
      return got && m?.t === "ok";
    });
    if (me !== round) return l.close();
    saved.set("id", got.id); saved.set("token", got.token); enter(++round, l);
  } catch (e) {
    if (me === round) $("door-note").textContent = e instanceof Refused ? "That code is wrong or has run out. Press Phone on the PC again for a new one." : "I can't reach Glide on your PC. Is it running, and is Tailscale on?";
  } finally { go.disabled = false; go.textContent = "Connect"; }
}
$("door-go").onclick = pair; $("code").onkeydown = e => { if (e.key === "Enter") pair(); };

function atDoor(note = "") { round++; keys(false); wristAway(); show($("main"), false); show($("nap"), false); show($("door"), true); $("door-note").textContent = note; $("code").value = ""; show($("home"), !(navigator.standalone || matchMedia("(display-mode: standalone)").matches)); }
function forget() { round++; const l = link; link = null; dormant = wanted = false; waking = 0; quiet(); hush(); if (l) { l.closed = null; l.close(); } ["id", "token", "pc"].forEach(saved.drop); }

/** Keeps trying for as long as the app is on the screen. */
async function connect() {
  const me = ++round; show($("door"), false); show($("main"), true); paint(); napped();
  for (let n = 0; me === round; n++) {
    try { const l = await Link.open({ t: "hello", id: saved.get("id"), token: saved.get("token") }, m => m?.t === "ok"); if (me !== round) return l.close(); return enter(me, l); }
    catch (e) { if (me !== round) return; if (e instanceof Refused && e.message === "unknown") { forget(); return atDoor("The PC does not know this phone any more. Get a new code."); } }
    if (n >= 1) { const s = `Can't reach ${pcName()}. Is it on, and is Tailscale on here?`; $("status").textContent = s; if (wanted) $("nap-note").textContent = s; }
    await sleep(Math.min(5000, 800 * (n + 1)));
  }
}
/** Let in. */
function enter(me, l) {
  const ok = l.hello; saved.set("pc", ok.pc || "PC"); link = l; asks(""); title = ""; doing = ok.doing || "idle"; dormant = !!ok.dormant; tongue(ok.lang);
  l.take = (kind, m, b) => { if (link !== l) return; if (kind === "J") take(m); else if (kind === "V") screen.picture(l, b); else if (kind === "S" && playing) S.put(b); }; l.closed = () => lost(me, l);
  show($("door"), false); show($("main"), true); say("", "");
  if (dormant) { const failed = waking > 0; waking = 0; keys(false); paint(); napped(); if (failed) $("nap-note").textContent = "Glide closed again before it was ready. You can try once more."; if (wanted) wake(); return; }
  wanted = false; waking = 0; napped(); mic.busy(doing === "busy"); paint(); awake(); screen.size(ok.w, ok.h); screen.live = true; screen.tell(true); if (saved.on("sound") && S.running()) hear();
}
function lost(me, l) {
  if (link !== l) return;
  link = null; dormant = false; quiet(); hush(); screen.live = false; screen.draw(); asks(""); mic.busy(false); napped();
  if (me !== round || document.hidden) return;
  if (l.gone) { round++; paint(); $("status").textContent = "Another phone is connected now"; say("", "Another phone took over. Close and open Glide here to take it back."); return; }
  say("", ""); connect();
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { round++; dormant = wanted = false; waking = 0; quiet(); hush(); S.leave(); speechSynthesis?.cancel(); const l = link; link = null; if (l) { l.closed = null; l.close(); } screen.live = false; }
  else if (saved.get("token")) connect();
});
let lock;
/** The phone's screen stays on while it shows the PC. */
async function awake() { try { if (!lock || lock.released) lock = await navigator.wakeLock?.request("screen"); } catch { /* low battery, for example */ } }

function take(m) {
  const s = m.text || "";
  switch (m.t) {
    case "at": screen.pointer(m.x, m.y); break;
    case "words":
      if (waiting) { $("words").textContent = s; break; }
      if (!s && m.end) { say("I didn't hear anything", ""); tidy(1800); } else { say(s, ""); if (m.end) tidy(5000); }
      break;
    case "answer": if (!waiting) { const w = $("words").textContent; say(w === "Listening" ? "" : w, s); aloud(s); } break;
    case "ask": asks(m.kind || "yesno"); say("", s); aloud(s); break;
    case "asked": asks(""); say("", ""); break;
    case "title": title = s; paint(); break;
    case "doing": doing = m.s; mic.busy(doing === "busy"); if (doing !== "busy") title = ""; if (doing === "done") tidy(1500); paint(); break;
    case "lang": tongue(m.v); break;
    case "watch": wrist(m); break;
    case "sound": if (m.bad && playing) noSound("Windows does not hand over the PC's sound"); break;
    case "dark": screen.dark = "Windows is locked or is asking for permission"; screen.draw(); break;
    case "blocked": hint("Windows does not let me click in that window. It may be running as administrator"); break;
    case "gone": if (link) link.gone = true; break;
  }
}
/** The line at the top. */
function paint() {
  $("status").textContent = !link ? "Connecting to " + pcName() : doing === "busy" ? title || "Working" : doing === "asleep" ? "Glide is asleep. Talk to wake it" : pcName();
  $("dot").className = !link ? "" : doing === "busy" ? "busy" : "good"; const b = $("sound"); show(b, link && !dormant); b.replaceChildren(icon(playing ? "sound" : "off")); b.setAttribute("aria-label", playing ? "Turn the PC's sound off" : "Turn the PC's sound on");
}

// -- dormant --------------------------------------------------------------------------------------------
/** Starts Glide on the PC. Pressed before the PC has answered: as soon as it does. */
function wake() { wanted = !dormant || !link; if (!wanted) { waking = now(); dormant = false; send({ t: "wake" }); setTimeout(napped, LONG + 100); } napped(); }
$("nap-go").onclick = wake;
function napped() {
  const late = waking > 0 && now() - waking > LONG, on = dormant || wanted || waking > 0, still = dormant && !wanted; show($("nap"), on); if (!on) return;
  $("nap-name").textContent = still ? "Glide is dormant" : wanted ? "Looking for " + pcName() : "Waking Glide";
  $("nap-note").textContent = still ? pcName() + " is on and waiting." : wanted ? "Glide starts as soon as the PC answers." : late ? "This takes longer than it should. The PC may be locked or showing a message." : "This takes about 15 seconds.";
  $("nap-go").style.visibility = still || late && !wanted ? "visible" : "hidden";
}

// -- the PC's screen --------------------------------------------------------------------------------------------
const ARROW = new Path2D("M0 0V17L4.2 13.2 7 19.4 9.9 18.1 7.2 12.2 12.6 12z"), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const screen = {
  c: $("screen"), w: 0, h: 0, wide: 1920, high: 1080, zoom: 1, midX: 960, midY: 540, left: 0, top: 0, scale: 1, curX: 0, curY: 0, movedAt: -9999, wheelX: 0, wheelY: 0, live: false, dark: "", whole: null, part: null, ring: null, chain: Promise.resolve(),
  size(w, h) { if (w < 1 || h < 1) return; if (w !== this.wide || h !== this.high) { Object.assign(this, { wide: w, high: h, zoom: 1, midX: w / 2, midY: h / 2, whole: null, part: null }); } this.place(); },
  picture(l, b) {
    const v = new DataView(b.buffer, b.byteOffset, b.byteLength), n = v.getUint32(0), [x0, y0, x1, y1] = [4, 6, 8, 10].map(i => v.getUint16(i));
    this.chain = this.chain.then(async () => {          // one after the other, and the next is asked for only when this one is there
      let p; try { p = await createImageBitmap(new Blob([b.subarray(12)], { type: "image/jpeg" })); } catch { /* a broken one: the next comes soon */ }
      l.send({ t: "got", n }); if (!p) return; if (link !== l) return p.close(); this.dark = "";
      if (!x0 && !y0 && x1 >= this.wide && y1 >= this.high) { this.whole?.close(); this.whole = p; } else { this.part?.p.close(); this.part = { p, x0, y0, x1, y1 }; }
      this.draw();
    });
  },
  pointer(x, y) { if (now() - this.movedAt < 250) return; this.curX = x; this.curY = y; this.draw(); },        // the finger knows better
  // where things are
  place() {
    const { w, h, wide, high } = this; if (!w || !h) return; this.scale = Math.min(w / wide, h / high) * this.zoom; const pw = wide * this.scale, ph = high * this.scale;
    this.left = pw <= w ? (w - pw) / 2 : clamp(w / 2 - this.midX * this.scale, w - pw, 0); this.top = ph <= h ? (h - ph) / 2 : clamp(h / 2 - this.midY * this.scale, h - ph, 0);
    if (pw > w) this.midX = (w / 2 - this.left) / this.scale; if (ph > h) this.midY = (h / 2 - this.top) / this.scale; this.draw(); this.tell(false);
  },
  /** Tells the PC which part is looked at, a few times a second at most. */
  tell(at_once) {
    if (!this.live || !this.w) return;
    if (!at_once && now() - (this.saidAt || 0) < 100) { this.later ??= setTimeout(() => { this.later = null; this.tell(true); }, 100); return; }
    this.saidAt = now(); const p = (px, all) => clamp(px / this.scale / all, 0, 1);
    send({ t: "view", on: true, w: Math.min(1920, Math.round(this.w * this.dots)), x0: p(-this.left, this.wide), y0: p(-this.top, this.high), x1: p(this.w - this.left, this.wide), y1: p(this.h - this.top, this.high) });
  },
  fit() { this.zoom = 1; this.place(); },
  pcX(x) { return clamp((x - this.left) / this.scale, 0, this.wide - 1); }, pcY(y) { return clamp((y - this.top) / this.scale, 0, this.high - 1); },
  draw() { this.due ??= requestAnimationFrame(() => { this.due = null; this.paint(); }); },
  paint() {
    const g = this.c.getContext("2d"), { left, top, scale, wide, high, part, ring } = this; g.setTransform(this.dots, 0, 0, this.dots, 0, 0); g.clearRect(0, 0, this.w, this.h);
    if (this.dark || !this.whole) {
      g.fillStyle = "#26132e"; g.beginPath(); g.rect(left, top, wide * scale, high * scale); g.fill(); g.fillStyle = "#b9a3c2"; g.font = "14px -apple-system, system-ui, sans-serif"; g.textAlign = "center";
      g.fillText(this.dark || (this.live ? "Getting the picture" : ""), this.w / 2, this.h / 2, this.w - 20); return;
    }
    g.imageSmoothingQuality = "high"; g.drawImage(this.whole, left, top, wide * scale, high * scale);
    if (part && this.zoom > 1.01) g.drawImage(part.p, left + part.x0 * scale, top + part.y0 * scale, (part.x1 - part.x0) * scale, (part.y1 - part.y0) * scale);
    g.save(); g.translate(left + this.curX * scale, top + this.curY * scale); const k = fingers.pointer ? 1.15 : .85; g.scale(k, k); g.fillStyle = "#fff"; g.fill(ARROW); g.lineWidth = 1.3; g.strokeStyle = "#160a1c"; g.stroke(ARROW); g.restore();
    const t = ring ? (now() - ring.at) / 320 : 1;
    if (t < 1) { const e = 1 - (1 - t) ** 3; g.globalAlpha = 1 - t; g.lineWidth = 2.5 * (1 - t) + .5; g.strokeStyle = ring.right ? "#ff585c" : "#ff54b0"; g.beginPath(); g.arc(left + ring.x * scale, top + ring.y * scale, 8 + 18 * e, 0, 7); g.stroke(); g.globalAlpha = 1; this.draw(); }       // where the click went
  },
  // what the fingers do
  here(t, more) { send({ t, x: Math.round(this.curX), y: Math.round(this.curY), ...more }); },
  go(x, y) { this.curX = clamp(x, 0, this.wide - 1); this.curY = clamp(y, 0, this.high - 1); this.movedAt = now(); this.draw(); },
  goTo(x, y) { if (!fingers.pointer) this.go(this.pcX(x), this.pcY(y)); },
  tap(x, y, right) {
    const m = 12; if (!fingers.pointer && (x < this.left - m || y < this.top - m || x > this.left + this.wide * this.scale + m || y > this.top + this.high * this.scale + m)) return;
    this.goTo(x, y); this.ring = { x: this.curX, y: this.curY, right, at: now() }; this.draw(); this.here("click", { b: right ? "right" : "left" });
  },
  /** An iPhone does not let web pages buzz, so the hold is shown. */
  held() { this.ring = { x: fingers.pointer ? this.curX : this.pcX(fingers.x0), y: fingers.pointer ? this.curY : this.pcY(fingers.y0), right: true, at: now() }; this.draw(); },
  grab(x, y) { this.goTo(x, y); this.here("down"); }, drop() { this.here("up"); },
  drag(x, y, dx, dy) { if (fingers.pointer) this.point(dx, dy); else { this.goTo(x, y); this.here("move"); } },
  point(dx, dy) {
    const gain = (.8 + Math.min(1.6, Math.hypot(dx, dy) * .09)) * Math.max(1, this.wide / 420) / Math.sqrt(this.zoom); this.go(this.curX + dx * gain, this.curY + dy * gain); this.here("move");          // slow = exact, quick = far
    if (this.zoom > 1.01) { const vw = this.w / this.scale / 2 * .7, vh = this.h / this.scale / 2 * .7; this.midX = clamp(this.midX, this.curX - vw, this.curX + vw); this.midY = clamp(this.midY, this.curY - vh, this.curY + vh); this.place(); }
  },
  slide(x, y, dx, dy) { if (this.zoom > 1.01) { this.midX -= dx / this.scale; this.midY -= dy / this.scale; this.place(); } else this.scroll(x, y, dx, dy); },
  scroll(x, y, dx, dy) {
    this.wheelX += dx; this.wheelY += dy; const step = 26; let nx = Math.trunc(this.wheelX / step), ny = Math.trunc(this.wheelY / step);
    if (Math.abs(this.wheelY) > Math.abs(this.wheelX) * 1.5) { nx = 0; this.wheelX = 0; }          // a slanted finger still means up or down
    if (!nx && !ny) return; this.wheelX -= nx * step; this.wheelY -= ny * step; this.goTo(x, y); this.here("wheel", { dy: ny, dx: -nx });
  },
  pinch(x, y, dx, dy, by) {
    const px = (x - dx - this.left) / this.scale, py = (y - dy - this.top) / this.scale; this.zoom = clamp(this.zoom * by, 1, 8);          // this spot of the PC's screen stays between the fingers
    const s = Math.min(this.w / this.wide, this.h / this.high) * this.zoom; this.midX = px + (this.w / 2 - x) / s; this.midY = py + (this.h / 2 - y) / s; this.place();
  },
};
const fingers = new Gestures(screen, 8);
new ResizeObserver(() => { const r = $("stage").getBoundingClientRect(); screen.dots = Math.min(3, devicePixelRatio || 1); screen.w = r.width; screen.h = r.height; screen.c.width = Math.round(r.width * screen.dots); screen.c.height = Math.round(r.height * screen.dots); screen.place(); screen.paint(); }).observe($("stage"));

const down = new Map(); let holding;
function finger(e) { const r = screen.c.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
screen.c.addEventListener("pointerdown", e => {
  e.preventDefault(); show($("menu"), false); if (!screen.live || e.button) return; try { screen.c.setPointerCapture(e.pointerId); } catch { /* already gone */ }
  down.set(e.pointerId, finger(e)); clearTimeout(holding); const all = [...down.values()];
  if (all.length === 1) { screen.wheelX = screen.wheelY = 0; fingers.down(...all[0], now()); holding = setTimeout(() => fingers.hold(now()), HOLD + 5); } else if (all.length === 2) fingers.second(...all[0], ...all[1]);
});
screen.c.addEventListener("pointermove", e => { if (!down.has(e.pointerId)) return; down.set(e.pointerId, finger(e)); const all = [...down.values()]; if (all.length > 1) fingers.move2(...all[0], ...all[1]); else fingers.move(...all[0], now()); });
screen.c.addEventListener("pointerup", e => { if (!down.delete(e.pointerId)) return; if (down.size) fingers.lift(now()); else { clearTimeout(holding); fingers.up(now()); } });
screen.c.addEventListener("pointercancel", () => { down.clear(); clearTimeout(holding); fingers.cancel(); });
for (const n of ["touchstart", "touchmove"]) screen.c.addEventListener(n, e => e.preventDefault(), { passive: false });
for (const n of ["contextmenu", "gesturestart", "dblclick"]) document.addEventListener(n, e => e.preventDefault());

// -- talking -------------------------------------------------------------------------------------------------------
const mic = {
  b: $("mic"), on: false, stays: false, was: false, at: 0,
  build() {
    const p = []; for (let i = 0; i < 120; i++) { const a = Math.PI * 2 * i / 120, c = Math.cos(a), s = Math.sin(a), k = 37 * (Math.abs(c) ** 4.6 + Math.abs(s) ** 4.6) ** (-1 / 4.6); p.push((56 + k * c).toFixed(1) + " " + (56 + k * s).toFixed(1)); }        // the same soft square as Glide's icon
    const d = "M" + p.join("L") + "Z", sun = svg("linearGradient", { id: "sun", x1: 0, y1: 0, x2: 0, y2: 1 }, ...[["0", "#ff5cf0"], [".5", "#ff54b0"], ["1", "#ff585c"]].map(([offset, c]) => svg("stop", { offset, "stop-color": c })));
    this.halos = [svg("path", { d, class: "shape halo" }), svg("path", { d, class: "shape halo" })];
    this.b.append(svg("svg", { viewBox: "0 0 112 112", "aria-hidden": "true" }, svg("defs", {}, sun), ...this.halos, svg("path", { d, class: "shape" }), svg("path", { class: "sign", d: "M50.3 45.7a5.7 5.7 0 0 1 11.4 0v8a5.7 5.7 0 0 1-11.4 0zM44.7 55a11.5 11.5 0 0 0 22.6 0M56 65v7" }), svg("rect", { class: "square", x: 45.6, y: 45.6, width: 20.8, height: 20.8, rx: 3.5 }), svg("circle", { class: "work", cx: 56, cy: 56, r: 51 })));
  },
  look() { this.b.classList.toggle("live", this.on); this.b.classList.toggle("stays", this.stays); this.b.setAttribute("aria-pressed", this.on); this.loud(0); },
  busy(v) { this.b.classList.toggle("busy", v); },
  loud(v) { this.halos.forEach((h, i) => { h.style.transform = `scale(${this.on ? 1 + .1 * (i + 1) + v * .17 * (i + 1) : 1})`; }); },
  off() { this.on = this.stays = false; this.look(); },
};
mic.build();
mic.b.addEventListener("touchstart", e => e.preventDefault(), { passive: false });         // no magnifier, no selecting
mic.b.addEventListener("pointerdown", e => { if (e.button) return; try { mic.b.setPointerCapture(e.pointerId); } catch { /* already gone */ } mic.was = mic.on; mic.at = now(); if (!mic.on) begin(); });
const letGo = tap => { if (!mic.on) return; if (!mic.was && tap && now() - mic.at < 320) { mic.stays = true; mic.look(); talk.held = false; if (talk.live) send({ t: "talk", on: true, held: false }); hint("Listening until you tap again"); } else quiet(); };
mic.b.addEventListener("pointerup", () => letGo(true)); mic.b.addEventListener("pointercancel", () => letGo(false));
mic.b.addEventListener("keydown", e => { if (e.repeat || e.key !== " " && e.key !== "Enter") return; e.preventDefault(); if (mic.on) quiet(); else { begin(); mic.was = false; mic.at = now(); letGo(true); } });

let talk = null, reads = false, voiceAt = 0;         // one stretch of talking; an answer is read aloud
async function begin() {
  if (!link || dormant) return hint("Not connected to the PC yet");
  if (talk?.live) stopTalk(talk);
  const before = finishing;
  const t = talk = { held: true, over: false, live: false }, asked = saved.on("mic"); mic.on = true; mic.look(); speechSynthesis?.cancel(); reads = false; loud();
  if (waiting) $("words").textContent = "Listening"; else say("Listening", "");
  try { await S.listen(b => { if (talk === t && t.live) heard(b); }, () => { if (talk === t && mic.on) hint("No sound comes from this device's microphone. Close Glide completely and open it again"); }); } catch (e) {
    if (talk !== t) return; t.over = true; mic.off(); loud();
    say("", e?.name === "NotAllowedError" ? "Glide needs the microphone to hear you. You can allow it in the iPhone's Settings, under Apps, Safari, Microphone" : "The microphone could not be opened, so I could not hear you. Another app may be using it"); return;
  }
  saved.set("mic", "1"); await before;
  if (t.over || talk !== t || !link) { if (talk === t) { S.rested(); say("", ""); if (!asked) hint("Now hold the button and talk"); } return; }
  t.live = true; send({ t: "talk", on: true, held: t.held });
}
function heard(b) {
  const a = new Int16Array(b); let sum = 0; for (const v of a) sum += v * v;
  if (window.speechSynthesis?.speaking) voiceAt = now(); else if (reads && now() - voiceAt > 800) { reads = false; loud(); }          // the iPhone does not always say that it has finished reading
  if (reads) a.fill(0);          // Glide's own voice comes out of the phone: it must not obey itself
  link?.put("A", a); mic.loud(Math.min(1, Math.sqrt(sum / a.length) / 32768 * 12));
}
function stopTalk(t) {
  if (!t.live) return; t.live = false; clearTimeout(t.end); const l = link, how = S.health(), late = S.recorded();
  const end = b => { if (b) for (let i = 0; i < b.length; i += 48000) l?.put("M", b.subarray(i, i + 48000)); l?.send({ t: "mic", text: how + (b ? `; recording ${b.length} bytes` : "") }); l?.send({ t: "talk", on: false }); if (talk === t || !talk?.live) S.rested(); loud(); };
  if (late) finishing = late.then(end); else end();
}
let finishing = null;           // a recording is still on its way; the next talk begins after it
/** The end of the last word is still on its way, so it listens a little longer. */
function quiet() { if (!mic.on) return; mic.off(); const t = talk; t.over = true; if (t.live) t.end = setTimeout(() => stopTalk(t), 140); else loud(); }

// -- sound of the PC, and answers read aloud ----------------------------------------------------------------------------
let playing = false, plain = false;
async function hear() {
  hush(); if (!link || dormant) return; playing = true; paint(); const l = link;
  try { await S.play(() => { if (!plain) { plain = true; hear(); } else noSound("The phone could not play the PC's sound"); }); if (!plain && !await S.opus()) plain = true; } catch { return noSound("The phone could not play the PC's sound"); }
  if (link === l && playing) { loud(); l.send({ t: "sound", on: true, as: plain ? "pcm" : "opus" }); }
}
function hush() { playing = false; S.hush(); paint(); }
S.on.fresh = () => { if (playing) hear(); };
function noSound(why) { hush(); send({ t: "sound", on: false }); hint(why); }
/** Quiet while the button is held, or Glide would take a film for the user. */
function loud() { S.volume(mic.on || talk?.live ? 0 : reads ? .15 : 1); }
$("sound").onclick = () => { const on = !playing; saved.set("sound", on ? "1" : "0"); if (on) hear(); else { hush(); send({ t: "sound", on: false }); } hint(on ? "You hear what the PC plays" : "The PC's sound is off here"); };
let voiced = false;
document.addEventListener("pointerup", () => {
  if (link && !dormant) awake();
  if (saved.on("sound") && !playing && link && !dormant && !S.running()) S.unlock().then(() => { if (!playing && S.running() && saved.on("sound")) hear(); }); else if (playing) S.unlock();
  if (saved.on("speak") && !voiced && "speechSynthesis" in window) { voiced = true; speechSynthesis.speak(new SpeechSynthesisUtterance("")); }          // after this it may speak by itself
});
function aloud(s) {
  if (!saved.on("speak") || !s || !("speechSynthesis" in window)) return; speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(s); u.lang = /[\u05d0-\u05ea]/.test(s) ? "he-IL" : "en-US";
  u.onstart = () => { reads = true; voiceAt = now(); loud(); }; u.onend = u.onerror = () => setTimeout(() => { reads = speechSynthesis.speaking; loud(); }, 250); speechSynthesis.speak(u);
}

// -- typing ----------------------------------------------------------------------------------------------------------------
const held = new Set(), mods = {}, line = $("line");
const KEYS = [["⌫", "backspace"], ["Enter", "enter"], ["Esc", "esc"], ["Tab", "tab"], ["←", "left"], ["↑", "up"], ["↓", "down"], ["→", "right"], ["Copy", "ctrl+c"], ["Paste", "ctrl+v"], ["Undo", "ctrl+z"], ["Select all", "ctrl+a"],
  ["Switch app", "alt+tab"], ["Start", "win"], ["Desktop", "win+d"], ["Del", "delete"], ["Home", "home"], ["End", "end"], ["Page up", "pageup"], ["Page down", "pagedown"], ["F5", "f5"], ["F11", "f11"]];
function key(name, go) { const b = document.createElement("button"); b.textContent = name; b.onclick = go; b.onpointerdown = e => e.preventDefault(); $("row").append(b); return b; }          // the keyboard stays open
const marks = () => { for (const k in mods) { mods[k].classList.toggle("on", held.has(k)); mods[k].setAttribute("aria-pressed", held.has(k)); } };
for (const k of ["ctrl", "shift", "alt"]) mods[k] = key(k[0].toUpperCase() + k.slice(1), () => { if (!held.delete(k)) held.add(k); marks(); });
for (const [n, k] of KEYS) key(n, () => strike(k));
function strike(k) { if (!linked()) return; send({ t: "key", key: [...held].filter(m => !k.includes(m)).map(m => m + "+").join("") + k }); held.clear(); marks(); }
function panel(on) { show($("keys"), on); $("b-keys").setAttribute("aria-expanded", on); }
function keys(on) { panel(on); if (on) line.focus(); else line.blur(); }
const grow = () => { line.style.height = "auto"; line.style.height = Math.min(110, line.scrollHeight + 2) + "px"; }; line.oninput = grow;
for (const b of [$("ask"), $("type")]) b.onpointerdown = e => e.preventDefault();
$("ask").onclick = () => { const s = line.value.trim(); if (!s) return line.focus(); if (!linked()) return; if (waiting === "text") reply(s); else { send({ t: "ask", text: s.slice(0, 4000) }); say(s, ""); } line.value = ""; grow(); keys(false); };
$("type").onclick = () => { const s = line.value; if (!s) return line.focus(); if (!linked()) return; if (held.size && /^[A-Za-z0-9]$/.test(s.trim())) strike(s.trim().toLowerCase()); else { send({ t: "type", text: s.slice(0, 4000) }); hint("Typed on the PC"); } line.value = ""; grow(); };
/** The iPhone's keyboard covers the page instead of making it smaller, so while someone types, the app takes only the part that can still be seen.
 *  Not worked out from innerHeight: on some iPhones that shrinks together with the keyboard, and then the line stayed underneath. */
let field = null, checks = [];
function fitted() {
  const v = visualViewport, root = document.documentElement, body = document.body.classList, on = !!field && !!v, all = root.clientHeight;
  root.style.setProperty("--high", on ? v.height + "px" : "100%"); root.style.setProperty("--top", on ? v.offsetTop + "px" : "0px");
  body.toggle("tight", on && v.height < 260); if (!on || v.height < all * .85) body.remove("blind"); if (scrollX || scrollY) scrollTo(0, 0);
}
document.addEventListener("focusin", e => {
  if (!e.target.matches("textarea, input:not([readonly])") || !navigator.maxTouchPoints) return; field = e.target; document.body.classList.add("typing"); checks.forEach(clearTimeout); fitted();
  const look = last => { fitted(); if (last && visualViewport && visualViewport.height >= document.documentElement.clientHeight * .85) document.body.classList.add("blind"); if (field === $("code")) $("door-go").scrollIntoView({ block: "nearest" }); };
  checks = [setTimeout(look, 350, false), setTimeout(look, 800, true)];          // it slides in, and not every iPhone says when it is there
});
document.addEventListener("focusout", () => { field = null; checks.forEach(clearTimeout); document.body.classList.remove("typing"); fitted(); });
visualViewport?.addEventListener("resize", fitted); visualViewport?.addEventListener("scroll", fitted);

// -- the language they speak: chosen here or on the PC, the same for both ------------------------------------------------------------
const LANGS = [...$("lang").children];
/** An older Glide does not say which one it is: then there is nothing to choose. */
function tongue(v) { show($("lang"), v); for (const b of LANGS) { const on = b.dataset.v === v; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); } }
for (const b of LANGS) b.onclick = () => { if (!link) return hint("Not connected to the PC yet"); const v = b.dataset.v; tongue(v); send({ t: "lang", v }); hint(v === "he" ? "I listen for Hebrew only" : v === "en" ? "I listen for English only" : "I work out the language myself"); };

// -- the Apple Watch: its code is made here, because this phone is already known to the PC. See glide/watch.py -------------------------------
/** What the PC says about it. The code comes only once, right after it was made. */
function wrist(m) {
  const has = !!m.since; if ($("wrist").hidden) return; show($("w-new"), m.secret); $("w-secret").value = m.secret || ""; show($("w-make"), !m.secret); show($("w-drop"), has); $("w-make").textContent = has ? "Make a new code" : "Make a code";
  $("w-note").textContent = m.secret ? "Copy this code into the watch's shortcuts now. It is shown only once. Whoever has it can use Glide on your PC, so do not share the shortcuts." : has ? `A watch may use Glide since ${m.since}. A new code replaces the old one.` : "Your watch can use Glide through the Shortcuts app. It needs its own code first.";
}
function wristAway() { show($("wrist"), false); $("w-secret").value = ""; }
const askWrist = what => { if (link && !dormant) send({ t: "watch", do: what }); else $("w-note").textContent = "Not connected to the PC yet. Try again in a moment."; };
$("m-watch").onclick = () => { if (!link || dormant) return hint("Not connected to the PC yet"); for (const n of ["w-new", "w-make", "w-drop"]) show($(n), false); $("w-note").textContent = "This Glide on your PC does not know the watch yet. Close Glide there and start it again."; show($("wrist"), true); askWrist("look"); };          // an older Glide does not answer
$("w-make").onclick = () => { if ($("w-drop").hidden || confirm("Make a new code? The old one stops working.")) askWrist("new"); };
$("w-drop").onclick = () => { if (confirm("Remove the watch? Its shortcuts stop working.")) askWrist("drop"); };
$("w-copy").onclick = async () => { const b = $("w-copy"); try { await navigator.clipboard.writeText($("w-secret").value); b.textContent = "Copied"; } catch { $("w-secret").select(); b.textContent = "Hold the code to copy it"; } setTimeout(() => { b.textContent = "Copy the code"; }, 2500); };
$("w-close").onclick = wristAway;

// -- the bar and the menu --------------------------------------------------------------------------------------------------------
const mode = () => { small($("b-mode"), fingers.pointer ? "Pointer" : "Touch", fingers.pointer ? "pointer" : "touch"); screen.draw(); };
$("b-keys").onclick = () => keys($("keys").hidden);
$("b-mode").onclick = () => { fingers.pointer = !fingers.pointer; saved.set("pointer", fingers.pointer ? "1" : "0"); mode(); hint(fingers.pointer ? "Your finger moves the pointer. Tap to click" : "Tap where you want to click. Hold, then slide, to drag"); };
$("b-stop").onclick = () => { speechSynthesis?.cancel(); if (!linked()) return; send({ t: "stop" }); hint("Stopped"); };
$("b-more").onclick = () => { $("m-speak").setAttribute("aria-checked", saved.on("speak")); show($("m-dormant"), link); show($("menu"), $("menu").hidden); };
$("m-speak").onclick = () => { const on = !saved.on("speak"); saved.set("speak", on ? "1" : "0"); if (!on) speechSynthesis?.cancel(); };
$("m-fit").onclick = () => screen.fit(); $("m-dormant").onclick = () => { send({ t: "dormant" }); hint("Glide is closing on the PC. You can wake it from here"); };
$("m-forget").onclick = () => { if (confirm("Forget this PC? You will need a new code to connect again.")) { forget(); atDoor(); } };
$("menu").addEventListener("click", () => show($("menu"), false));
document.addEventListener("pointerdown", e => { if (!e.target.closest?.("#menu, #b-more")) show($("menu"), false); });

fingers.pointer = saved.on("pointer"); mode(); mic.look();
navigator.serviceWorker?.register("/sw.js").catch(() => {});
if (saved.get("token")) connect(); else atDoor();
