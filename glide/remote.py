"""The phone. This is the PC's side of the Glide apps for Android (phone/) and iPhone (phone/web/, through web.py): it sends the screen there and takes words, touches and keys back.

Everything goes through one encrypted connection (TLS). A phone is let in only after typing a code that is shown on this PC, once; from then on
it knows this PC's key and this PC knows the phone's secret (only its hash is kept). Only addresses from home networks and Tailscale are answered.
Messages: 4 bytes length, 1 byte kind (J: json, V: picture, A: sound of the microphone, S: sound of the PC, M: a recording of the microphone), then the content."""
import asyncio, collections, copy, hashlib, hmac, io, json, queue, secrets, socket, struct, threading, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from . import desktop as D
from .dormant import BIGGEST, PORT, Hello, Keys, addresses, ensure, near, read
from .log import log as note_down, oops
from .speech import BLOCK, RATE, Listener
from .watch import Gate, Wrist
from .web import Web

LETTERS, CODE_LIFE, TRIES, ROUNDS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789", 180, 5, 200_000

def proof(code, who, fp, nonce):
    """Shows that somebody knows the code, for this one connection only: fp is the key that the phone really sees, so nobody can sit in between."""
    k = hashlib.pbkdf2_hmac("sha256", code.encode(), b"glide-pair", ROUNDS)
    return hmac.new(k, f"{who}|{fp}|{nonce}".encode(), hashlib.sha256).hexdigest()

class Ear(Listener):
    """The phone's microphone, heard exactly like the one on the desk. Whatever comes from here is for Glide: they pressed the button."""
    def __init__(self, stt, agent, desk, tell):
        self.agent, self.desk, self.tell, self.held, self.talking, self.rest, self.lost = agent, desk, tell, False, False, b"", set()
        super().__init__(copy.copy(stt), self._part, self._final, quick=agent.quick, unfinished=self._more, on_alt=agent.other, on_error=lambda e: agent.ui("error", text="Something went wrong inside Glide, so I did not do that. The reason is in glide.log"))
        self.name = "phone-ear"; self.sound = queue.Queue(maxsize=600); self._uid = 10 ** 9        # numbers of its own: the agent keeps things by sentence
    def _more(self, t): return 120.0 if self.held else self.agent.hold(t)        # while the button is held nobody has to hurry
    def _part(self, uid, t, pause=False):
        if uid in self.lost: return
        self.agent.mine[uid] = "yes"; self.tell({"t": "words", "text": t}); self.agent.heard_partial(uid, t, pause)
    def _final(self, uid, t):
        if uid in self.lost: return
        self.agent.mine[uid] = "yes"; self.tell({"t": "words", "text": t, "end": True}); self.agent.heard(uid, t)
    def put(self, what, x=None):
        try: self.sound.put_nowait((what, x))
        except queue.Full:                      # the graphics card is far behind: better lose sound than the end of the sentence
            if what != "sound": self.sound.get_nowait(); self.sound.put_nowait((what, x))
    def run(self):
        while not self.stopping:
            try: what, x = self.sound.get(timeout=0.5)
            except queue.Empty: continue
            try: self._do(what, x)
            except Exception as e: oops(e); self._reset()
    def _do(self, what, x):
        if what == "on":
            self.held = bool(x)
            if not self.talking: self.got, self.peak, self.clip = 0, 0.0, b""; self.talking, self.desk.held, self.rest = True, True, b""; self._reset(); self._ring = collections.deque(maxlen=32); self.agent.wake()        # a fresh ring: the end of the last sentence is not the start of this one
        elif what == "sound" and self.talking:
            self.rest += x; n = BLOCK * 2; self.got += len(x) // 2; self.peak = max(self.peak, float(np.abs(np.frombuffer(x[:len(x) // 2 * 2], "<i2").astype(np.int32)).max(initial=0)) / 32768)
            while len(self.rest) >= n: b, self.rest = self.rest[:n], self.rest[n:]; self._feed(np.frombuffer(b, "<i2").astype(np.float32) / 32768)
        elif what == "clip" and self.talking and len(self.clip) < 20_000_000: self.clip += x
        elif what in ("off", "lost"):
            if not self.talking: return
            if what == "off" and self.clip and not self.peak: self._play(self.clip)
            some = self._buf is not None; note_down(f"phone: talked, {self.got / 16000:.1f} s of sound came, loudest {self.peak:.3f}" + (" (its microphone gave only silence)" if self.got and not self.peak else ""))
            if what == "lost" and some: self._forget(self._uid)
            elif some and len(self._buf) * BLOCK > 16000 * 0.35: self._end()
            else: self._reset(); self.tell({"t": "words", "text": "", "end": True})
            self.talking = self.held = self.desk.held = False
    def _play(self, clip):
        """Nothing came live, so the phone sent a recording of the whole talk instead: AAC from an iPhone, Opus from others."""
        import av           # comes with faster-whisper, whose own decode_audio does not get along with every version of it
        try:
            with av.open(io.BytesIO(clip)) as f: to = av.AudioResampler(format="s16", layout="mono", rate=RATE); a = [x.to_ndarray().ravel() for y in (*f.decode(audio=0), None) for x in to.resample(y)]
            a = (np.concatenate(a) if a else np.zeros(0)).astype(np.float32) / 32768
        except Exception as e: return note_down("phone: the recording could not be read:", type(e).__name__, str(e)[:100])
        note_down(f"phone: heard from a recording, {len(a) / RATE:.1f} s, loudest {float(np.abs(a).max(initial=0)):.3f}")
        a = a[:len(a) // BLOCK * BLOCK]        # all of it is one sentence: they let go at its end
        if len(a) and float(np.max(self.vad(a))) > 0.5: self._reset(); self._uid += 1; self._buf = [a[i:i + BLOCK] for i in range(0, len(a), BLOCK)]
    def _forget(self, uid):
        """The connection broke in the middle of a sentence: half a message must not be sent."""
        self.lost.add(uid); self._reset(); a = self.agent
        with a.lock: t = a.live.pop(uid, None); a.partial.pop(uid, None)
        if t: t.stop.set()
        note_down("phone: lost in the middle of a sentence")

class Touch(threading.Thread):
    """The phone as mouse and keyboard. To Glide it looks like the user's own hand, so it waits for it."""
    def __init__(self, hands, user, on_blocked):
        super().__init__(daemon=True, name="phone-hands"); self.hands, self.user, self.on_blocked, self.q, self.down, self.end = hands, user, on_blocked, queue.Queue(), set(), False
    def out(self, *evs):
        self.mine()
        if D.u32.SendInput(len(evs), (D.INPUT * len(evs))(*evs), D.C.sizeof(D.INPUT)) != len(evs): self.on_blocked(); return False
        return True
    def mine(self, keys=True):
        with self.user.lock: self.user.last = time.monotonic(); self.user.keyed = self.user.last if keys else self.user.keyed
    def run(self):
        while True:
            try: m = self.q.get(timeout=0.2)
            except queue.Empty:
                if self.down: self.mine()       # still holding it
                continue
            if m is None: self.drop(); return
            while m["t"] == "move" and not self.q.empty() and (n := self.q.queue[0]) and n["t"] == "move": m = self.q.get()
            try: self.do(m)
            except (ValueError, KeyError, TypeError) as e: note_down("phone sent something odd:", e)
            except Exception as e: oops(e)
    def drop(self):
        """Nothing may stay pressed when the phone goes away."""
        for b in list(self.down): self.button(b, False)
    def at(self, m):
        x, y = min(D.PW - 1, max(0, int(m["x"]))), min(D.PH - 1, max(0, int(m["y"]))); return self.hands._mouse(0x8001, round(x * 65535 / (D.PW - 1)), round(y * 65535 / (D.PH - 1)))
    FLAG = {"left": (2, 4), "right": (8, 16), "middle": (32, 64)}
    def button(self, b, on, *first): 
        if on: self.down.add(b)             # before sending: Windows may take the press and still report trouble
        if self.out(*first, self.hands._mouse(self.FLAG[b][0 if on else 1])) is not False and not on: self.down.discard(b)
    def do(self, m):
        t = m["t"]; h = self.hands; b = m.get("b", "left")
        if t == "move": self.out(self.at(m))
        elif t == "click": 
            d, u = self.FLAG[b]
            if self.out(*([self.at(m)] if "x" in m else []), h._mouse(d), h._mouse(u)) is False: self.out(h._mouse(u))        # only half of it may have arrived
        elif t == "down": self.button(b, True, self.at(m))
        elif t == "up": self.button(b, False, *([self.at(m)] if "x" in m else []))
        elif t == "wheel":
            n = lambda v: max(-10, min(10, int(v))) * 120
            evs = [h._mouse(f, data=n(m.get(k, 0))) for f, k in ((0x800, "dy"), (0x1000, "dx")) if n(m.get(k, 0))]
            if evs: self.out(*([self.at(m)] if "x" in m else []), *evs)
        elif t == "key": v = D.keys(str(m["key"])); self.out(*[h._key(k) for k in v], *[h._key(k, True) for k in reversed(v)])
        elif t == "type":
            for ch in str(m["text"])[:4000]:
                if ch == "\n": self.out(h._key(13), h._key(13, True))
                else:
                    u = ch.encode("utf-16-le"); us = [int.from_bytes(u[i:i + 2], "little") for i in range(0, len(u), 2)]
                    self.out(*[D.INPUT(1, D._U(ki=D.KI(0, c, 4 | up, 0, 0))) for up in (0, 2) for c in us])
                time.sleep(0.004)

class Eyes:
    """Pictures of the screen, no more than the phone can keep up with. Zoomed in, only that part is sent, sharper."""
    LEVELS = [(800, 38), (1080, 48), (1280, 60), (1600, 68), (1920, 76)]       # widest, JPEG quality
    def __init__(self, grab=None): self.grab, self.level, self.last, self.shown, self.full_at = grab or D._grab, 2, None, None, 0.0
    def region(self, v):
        """What the phone looks at, in whole screen pixels and a little wider; None for all of it."""
        x0, y0, x1, y1 = (max(0.0, min(1.0, float(v.get(k, d)))) for k, d in (("x0", 0), ("y0", 0), ("x1", 1), ("y1", 1)))
        if x1 - x0 > .85 and y1 - y0 > .85 or x1 - x0 < .01 or y1 - y0 < .01: return None
        mx, my = (x1 - x0) * .12, (y1 - y0) * .12
        return int(max(0, x0 - mx) * D.PW), int(max(0, y0 - my) * D.PH), int(min(1, x1 + mx) * D.PW), int(min(1, y1 + my) * D.PH)
    def look(self, view):
        """(x0, y0, x1, y1, jpeg) or None when nothing changed there."""
        from PIL import Image
        g = self.grab(); a = np.frombuffer(g.raw, np.uint8).reshape(g.height, g.width, 4); now = time.monotonic(); all_ = (0, 0, g.width, g.height)
        want = self.region(view) or all_; full = want == all_ or now - self.full_at > 1.5          # zoomed in: refresh what lies around it now and then
        r = all_ if full else want; key = (r, self.level, view.get("w")); cut = lambda p: p[r[1]:r[3], r[0]:r[2]]
        if full and want != all_: self.full_at = now
        same = self.last is not None and self.last.shape == a.shape and np.array_equal(cut(self.last), cut(a))
        if same and (key == self.shown or full and want != all_): return None
        most, quality = self.LEVELS[self.level]; w, h = r[2] - r[0], r[3] - r[1]; to = max(320, min(most, w, int(view.get("w") or 1280)))
        if full and want != all_: to = min(to, 1080)
        else: self.last, self.shown = a, key
        im = Image.frombuffer("RGB", (g.width, g.height), g.raw, "raw", "BGRX", 0, 1).crop(r)
        if to < w: im = im.resize((to, max(1, round(h * to / w))), Image.BILINEAR)
        b = io.BytesIO(); im.save(b, "JPEG", quality=quality); return (*r, b.getvalue())
    def took(self, s):
        """How long one picture needed to get there: smaller ones on a slow line, better ones on a fast one."""
        self.quick = getattr(self, "quick", 0) + 1 if s < .11 else 0
        if s > .3 and self.level: self.level -= 1; self.quick = 0
        elif self.quick > 25 and self.level < len(self.LEVELS) - 1: self.level += 1; self.quick = 0

class Session:
    """One phone that was let in."""
    def __init__(self, home, r, w, name):
        self.home, self.r, self.w, self.name = home, r, w, name; self.view, self.sent, self.n, self.free = {"on": False}, {}, 0, asyncio.Event(); self.free.set()
        self.touch = Touch(home.agent.hands, home.agent.user, lambda: home.tell({"t": "blocked"})); self.touch.start(); self.eyes = Eyes(home.grab); self.blocked = 0.0; self.sound = None
    def send(self, kind, data):
        if self.w.is_closing(): return
        if self.w.transport.get_write_buffer_size() > 4_000_000: return self.w.transport.abort()          # it does not read any more
        self.w.write(struct.pack(">IB", len(data) + 1, ord(kind)) + data)
    def say(self, m):
        if m["t"] == "blocked":
            if time.monotonic() - self.blocked < 4: return
            self.blocked = time.monotonic()
        self.send("J", json.dumps(m, ensure_ascii=False).encode())
    async def run(self):
        jobs = [asyncio.create_task(self.pictures()), asyncio.create_task(self.pointer())]
        try:
            while True:
                kind, data = await asyncio.wait_for(read(self.r), 12)          # it says something every 3 s, even when nothing happens
                if kind == "A" and self.home.now is self: self.home.ear.put("sound", data)
                elif kind == "M" and self.home.now is self: self.home.ear.put("clip", data)
                elif kind == "J": self.take(json.loads(data))
        finally:
            [j.cancel() for j in jobs]; self.touch.q.put(None); self.hear(False); self.w.close()
            if self.home.now is self: self.home.ear.put("lost")
    def take(self, m):
        t, a = m.get("t"), self.home.agent
        if self.home.now is not self: return            # another phone took over
        if t == "view": self.view = m; self.free.set()
        elif t == "got":
            at = self.sent.pop(m.get("n"), None)
            if at: self.eyes.took(time.monotonic() - at)
            self.free.set()
        elif t in ("move", "click", "down", "up", "wheel", "key", "type"): self.touch.q.put(m)
        elif t == "sound": self.hear(m.get("on") is True, m.get("as") == "pcm")
        elif t == "talk": self.home.ear.put("on" if m.get("on") else "off", m.get("held"))
        elif t == "ask" and str(m.get("text", "")).strip(): threading.Thread(target=self.home.guard, args=(a.command, str(m["text"])[:4000]), daemon=True).start()
        elif t == "reply":
            if a.question: a.reply(m.get("v"))
        elif t == "stop": a.stop_all()
        elif t == "mic": note_down("phone: microphone:", " ".join(str(m.get("text", "")).split())[:400])
        elif t == "lang":
            if (v := m.get("v")) in ("auto", "en", "he"): self.home.cfg["language"] = v; self.home.ui("language", to=v)          # at once, for what is said next; the window thread keeps it
        elif t == "watch":          # the Apple Watch: let it in, throw it out, or only ask
            k, new = self.home.keys, None; do = m.get("do")
            if do == "new": new = k.add_watch(); note_down("watch: let in by", self.name)
            elif do == "drop": k.drop_watch(); note_down("watch: removed by", self.name)
            self.say({"t": "watch", "since": k.watch["since"] if k.watch else "", **({"secret": new} if new else {})})
        elif t == "dormant":
            try: ensure()
            except OSError as e: return self.say({"t": "answer", "text": f"I stay on, because nothing would be left to wake me: {e}", "bad": True})
            note_down("phone: go dormant"); a.bye()
        elif t == "ping": self.say({"t": "pong", "at": m.get("at")})
    def hear(self, on, plain=False):
        """What the PC plays, on the phone too. Plain: for a phone that cannot unpack Opus; about 12 times as much to send."""
        if self.sound: self.sound.stop(); self.sound = None
        if not on: return
        loop, box = asyncio.get_running_loop(), []
        def here(f, *a):
            def go(): self.sound is box[0] and f(*a)            # an older one may still have something to say
            try: loop.call_soon_threadsafe(go)
            except RuntimeError: pass           # closing down
        def packet(b):
            if self.w.is_closing() or self.w.transport.get_write_buffer_size() > 1_500_000: return         # the line is stuck: it would only arrive too late
            self.send("S", bytes([plain]) + b)
        def failed(e): note_down("phone: no sound:", type(e).__name__, e); self.say({"t": "sound", "bad": True})
        box.append(self.home.sounds(lambda b: here(packet, b), lambda e: here(failed, e), plain)); self.sound = box[0]; self.sound.start()
    async def pictures(self):
        loop = asyncio.get_running_loop(); dark = False
        while True:
            t0 = loop.time()
            if not self.view.get("on") or len(self.sent) >= 2:
                self.free.clear()
                try: await asyncio.wait_for(self.free.wait(), 5)
                except TimeoutError: self.sent.clear()       # an answer got lost
                continue
            try: p = await loop.run_in_executor(self.home.camera, self.eyes.look, dict(self.view)); dark = False
            except Exception as e:              # the lock screen and Windows' own yes/no for administrators cannot be seen by programs
                if not dark: dark = True; note_down("phone: no picture:", type(e).__name__, e); self.say({"t": "dark"})
                await asyncio.sleep(1); continue
            if p: self.n += 1; self.sent[self.n] = time.monotonic(); self.send("V", struct.pack(">I4H", self.n, *p[:4]) + p[4])
            await asyncio.sleep(max(0.004, (1 / 25 if p else 1 / 15) - (loop.time() - t0)))
    async def pointer(self):
        last = None
        while True:
            if self.view.get("on") and (c := D.cursor()) != last: last = c; self.say({"t": "at", "x": c[0], "y": c[1]})
            await asyncio.sleep(1 / 30)

class Phone:
    """The door: waits for phones, checks who they are and passes on Glide's news."""
    def __init__(self, cfg, agent, stt, desk, ui, keys=None, host="0.0.0.0", grab=None, sounds=None):
        self.cfg, self.agent, self.desk, self.ui, self.keys, self.host, self.grab = cfg, agent, desk, ui, keys or Keys(), host, grab
        self.sounds = sounds or self._sounds; self.wrist = Wrist(agent)
        self.ear = Ear(stt, agent, desk, self.tell); self.ear.start(); self.loop, self.now, self.code, self.port, self.web_port = None, None, None, 0, 0; self.camera = ThreadPoolExecutor(1, "phone-camera"); self.doing, self.at_door, self.lock = "idle", 0, threading.Lock()
    def _sounds(self, *a):
        from .sound import Stream           # only when a phone wants to hear something
        return Stream(*a)
    def guard(self, f, *a):
        try: f(*a)
        except Exception as e: oops(e)

    # -- on and off -------------------------------------------------------------
    def start(self):
        """Opens the door; an OSError says why it did not work."""
        with self.lock:
            if self.loop: return
            up, box = threading.Event(), []
            def go():
                loop = asyncio.SelectorEventLoop(); asyncio.set_event_loop(loop)
                try: server, udp, web = loop.run_until_complete(self._open()); self.loop = loop
                except Exception as e: box.append(e); loop.close(); return up.set()
                up.set()
                try: loop.run_forever()
                finally:
                    server.close(); udp and udp.close(); web and web.close(); [t.cancel() for t in asyncio.all_tasks(loop)]
                    loop.run_until_complete(asyncio.sleep(0.05)); loop.close()
            threading.Thread(target=go, daemon=True, name="phone").start(); up.wait(40)
            if box: note_down("phone: could not start:", box[0]); raise box[0] if isinstance(box[0], OSError) else OSError(str(box[0]))
            note_down("phone: waiting on port", self.port)
    async def _open(self):
        c = self.keys.context(); s = await asyncio.start_server(self._come, self.host, self.cfg.get("phone_port", PORT), ssl=c, ssl_handshake_timeout=8, ssl_shutdown_timeout=2, limit=BIGGEST * 2); self.port = s.sockets[0].getsockname()[1]; udp = None
        try: udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: Hello(self), local_addr=(self.host, self.port))
        except OSError as e: note_down("phone: cannot be found by itself, only by address:", e)
        try: web = await Web(self._come, Gate(self.keys, self.wrist.do)).open(self.cfg.get("phone_port", PORT) and self.port + 1); self.web_port = web.port
        except OSError as e: web = None; note_down("phone: no iPhone app:", e)
        return s, udp, web
    def stop(self):
        with self.lock: loop, self.loop, self.code = self.loop, None, None
        if loop: self.ear.put("lost"); loop.call_soon_threadsafe(loop.stop)
    def forget(self):
        self.keys.forget(); s = self.now
        if s and self.loop: self.loop.call_soon_threadsafe(s.w.transport.abort)
    def new_code(self):
        c = "".join(secrets.choice(LETTERS) for _ in range(8)); self.code = [c, time.monotonic() + CODE_LIFE, TRIES]; return f"{c[:4]}-{c[4:]}"
    @property
    def connected(self): return self.now.name if self.now else ""

    # -- a phone at the door ------------------------------------------------------
    async def _come(self, r, w):
        ip = (w.get_extra_info("peername") or ("",))[0]; s = None
        if not near(ip) or self.at_door >= 6: return w.transport.abort()
        self.at_door += 1
        try:
            try:
                kind, data = await asyncio.wait_for(read(r, 4096), 10); m = json.loads(data) if kind == "J" else {}
                name = await self._pair(m, w) if m.get("t") == "pair" else self.keys.phones[str(m["id"])]["name"] if m.get("t") == "hello" and self.keys.knows(m.get("id"), m.get("token")) else None
                if not name:
                    await asyncio.sleep(1); note_down("phone: turned away", ip); t = json.dumps({"t": "no", "why": "code" if m.get("t") == "pair" else "unknown"}).encode(); w.write(struct.pack(">IB", len(t) + 1, 74) + t); await w.drain(); return w.close()
            finally: self.at_door -= 1
            old, s = self.now, Session(self, r, w, name); self.now = s
            if old: old.say({"t": "gone"}); old.w.close(); self.ear.put("lost")
            a = self.agent; s.say({"t": "ok", "w": D.PW, "h": D.PH, "pc": socket.gethostname(), "at": addresses(), "port": self.port, "lang": self.cfg.get("language", "auto"), "doing": self.doing if a.tasks else "asleep" if a.asleep else "idle"})
            if a.question: s.say({"t": "ask", "kind": a.question, "text": a.asking})
            note_down("phone: connected:", name); self._awake(True); self.ui("phone", on=True, text=name); await s.run()
        except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, TimeoutError, asyncio.IncompleteReadError) as e: note_down("phone: closed:", type(e).__name__, str(e)[:80])
        finally:
            w.close()
            if s and self.now is s: self.now = None; self._awake(False); self.ui("phone", on=False, text=s.name)
    async def _pair(self, m, w):
        c = self.code; nonce = str(m.get("nonce", ""))
        if not c or time.monotonic() > c[1] or c[2] <= 0 or len(nonce) < 16: return None
        fp = getattr(w, "key", self.keys.fp); c[2] -= 1; loop = asyncio.get_running_loop()        # counted before the slow sum, so many at once do not get more tries
        if not hmac.compare_digest(await loop.run_in_executor(None, proof, c[0], "phone", fp, nonce), str(m.get("proof", ""))): return None
        if self.code is not c: return None                    # somebody else was quicker with it
        self.code = None; name = " ".join(str(m.get("name") or "Phone").split())[:40]; i, token = self.keys.add(name)
        t = json.dumps({"t": "paired", "id": i, "token": token, "proof": await loop.run_in_executor(None, proof, c[0], "pc", fp, nonce)}).encode(); w.write(struct.pack(">IB", len(t) + 1, 74) + t); self.ui("paired", text=name); return name
    def _awake(self, on):
        """The PC must not fall asleep under the phone's fingers. Always from this one thread."""
        D.k32.SetThreadExecutionState(0x80000003 if on else 0x80000000)

    # -- news ---------------------------------------------------------------------
    def tell(self, m):
        loop = self.loop
        if not loop or not self.now: return
        def go(): self.now and self.now.say(m)
        try: loop.call_soon_threadsafe(go)
        except RuntimeError: pass           # closing down
    def news(self, name, k):
        """Every event of Glide passes here on its way to the screen. Steps are left out: they are only noise there."""
        self.wrist.news(name, k); t = str(k.get("text") or "")
        if name in ("thinking", "acting"): self.state("busy")
        elif name in ("answer", "error"): self.tell({"t": "answer", "text": t, "bad": name == "error"}); self.state("idle")
        elif name == "note": self.tell({"t": "answer", "text": t, "bad": False})
        elif name == "question": self.tell({"t": "ask", "kind": k["kind"], "text": t})
        elif name == "answered": self.tell({"t": "asked"})
        elif name == "title": self.tell({"t": "title", "text": t})
        elif name in ("done", "idle", "stopped", "awake"): self.state("done" if name == "done" else "idle")
        elif name in ("asleep", "bye"): self.state("asleep")
        elif name == "hearing" and k.get("mine") and not self.ear.talking: self.tell({"t": "words", "text": t})
    def state(self, s):
        if s in ("idle", "done") and self.agent.tasks: s = "busy"           # the other task is still at it
        if s != self.doing or s == "done": self.doing = s; self.tell({"t": "doing", "s": s})
