"""Dormant: a very small program that starts with Windows and waits for the phone while Glide itself is closed.

No microphone, no speech models, no Claude, no window. It answers on the phone's port with the same key and the same list of phones as remote.py. When a
known phone says "wake" it starts Glide and gives the port up; when Glide is closed again, however that happened, it takes the port back.
Started by `Glide dormant.lnk` in the Startup folder and by Glide (`ensure`). Only the standard library here, so it stays small."""
import asyncio, ctypes, hashlib, hmac, ipaddress, json, os, secrets, shutil, socket, ssl, struct, subprocess, sys, threading, time
from pathlib import Path
from . import config
from .config import ROOT
from .watch import Gate, say
from .web import Web

PORT, BIGGEST = 47800, 64 * 1024         # BIGGEST: longest message a phone may send
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
GLIDE, ME = "Local\\GlideAssistant", "Local\\GlideDormant"         # a mutex each: whoever runs has it
k32 = ctypes.WinDLL("kernel32", use_last_error=True); k32.OpenMutexW.restype = k32.CreateMutexW.restype = ctypes.c_void_p; k32.CloseHandle.argtypes = [ctypes.c_void_p]

# -- shared with remote.py ------------------------------------------------------
def near(ip):
    """Is it an address of a home network, of Tailscale or of this PC? Everybody else gets no answer at all."""
    try: a = ipaddress.ip_address(ip)
    except ValueError: return False
    return a.version == 4 and (a.is_loopback or a in TAILSCALE or any(a in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")))

def addresses():
    """Where this PC can be reached, for the phone to remember. Tailscale's address is among them as soon as it is installed."""
    try: found = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError: return []
    return sorted(a for a in found if near(a) and not a.startswith(("127.", "169.254.")))

class Keys:
    """This PC's certificate and the phones that may come in, in phone-keys/."""
    def __init__(self, folder=None):
        self.dir = folder or ROOT / "phone-keys"; self.key, self.cert, self.file = self.dir / "key.pem", self.dir / "cert.pem", self.dir / "phones.json"; self.lock = threading.Lock()
        try: self.phones = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError): self.phones = {}
        self.watch_file = self.dir / "watch.json"
        try: self.watch = json.loads(self.watch_file.read_text("utf-8"))
        except (OSError, ValueError): self.watch = None
    def context(self):
        if not (self.key.exists() and self.cert.exists()): self._make()
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.minimum_version = ssl.TLSVersion.TLSv1_2; c.load_cert_chain(self.cert, self.key)
        self.fp = hashlib.sha256(ssl.PEM_cert_to_DER_cert(self.cert.read_text())).hexdigest(); return c
    def _make(self):
        exe = shutil.which("openssl") or next((p for p in (r"C:\Program Files\Git\mingw64\bin\openssl.exe", r"C:\Program Files\Git\usr\bin\openssl.exe") if os.path.exists(p)), None)
        if not exe: raise OSError("Git for Windows is needed once, to make the key for the phone connection")
        self.dir.mkdir(parents=True, exist_ok=True); conf = self.dir / "openssl.cnf"; conf.write_text("[req]\ndistinguished_name=d\nx509_extensions=x\nprompt=no\n[d]\nCN=Glide\n[x]\nbasicConstraints=critical,CA:FALSE\n")
        r = subprocess.run([exe, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-sha256", "-days", "9000", "-config", str(conf), "-keyout", str(self.key), "-out", str(self.cert)], capture_output=True, text=True, timeout=30, creationflags=0x08000000)
        conf.unlink(missing_ok=True)
        if r.returncode: [p.unlink(missing_ok=True) for p in (self.key, self.cert)]; raise OSError("Could not make the key for the phone connection: " + r.stderr[-200:])
    def _save(self): t = self.file.with_suffix(".tmp"); t.write_text(json.dumps(self.phones, ensure_ascii=False, indent=1), "utf-8"); os.replace(t, self.file)
    def add(self, name):
        i, token = secrets.token_hex(8), secrets.token_hex(32)
        with self.lock: self.phones[i] = {"name": name, "hash": hashlib.sha256(token.encode()).hexdigest(), "since": time.strftime("%Y-%m-%d")}; self._save()
        return i, token
    def knows(self, i, token):
        p = self.phones.get(str(i)); h = hashlib.sha256(str(token).encode()).hexdigest()
        return hmac.compare_digest(p["hash"] if p else "0" * 64, h) and bool(p)
    def forget(self):
        with self.lock: self.phones = {}; self.dir.mkdir(parents=True, exist_ok=True); self._save()
        self.drop_watch()           # a phone let it in
    def add_watch(self):
        """A new secret for the Apple Watch, in place of the one before."""
        token = secrets.token_hex(32); w = {"hash": hashlib.sha256(token.encode()).hexdigest(), "since": time.strftime("%Y-%m-%d")}
        with self.lock: t = self.watch_file.with_suffix(".tmp"); t.write_text(json.dumps(w), "utf-8"); os.replace(t, self.watch_file); self.watch = w
        return token
    def drop_watch(self):
        with self.lock: self.watch = None; self.watch_file.unlink(missing_ok=True)
    def knows_watch(self, token): w = self.watch; return hmac.compare_digest(w["hash"] if w else "0" * 64, hashlib.sha256(str(token).encode()).hexdigest()) and bool(w)

async def read(r, most=BIGGEST):
    n, kind = struct.unpack(">IB", await r.readexactly(5))
    if not 1 <= n <= most: raise ValueError("message too long")
    return chr(kind), await r.readexactly(n - 1)
def pack(m): b = json.dumps(m, ensure_ascii=False).encode(); return struct.pack(">IB", len(b) + 1, 74) + b

class Hello(asyncio.DatagramProtocol):
    """'Is there a Glide here?' on the home network. Says only the PC's name and which key it has."""
    def __init__(self, home): self.home, self.t = home, None
    def connection_made(self, t): self.t = t
    def error_received(self, e): pass
    def datagram_received(self, data, at):
        if data == b"glide?" and near(at[0]): self.t.sendto(json.dumps({"glide": 1, "pc": socket.gethostname(), "port": self.home.port, "key": self.home.keys.fp}).encode(), at)

# -- who is running ---------------------------------------------------------------
def held(name):
    h = k32.OpenMutexW(0x100000, False, name)
    if h: k32.CloseHandle(h)
    return bool(h)
def spawn(module):
    """Starts one of our programs by itself: it has no window and goes on when this one ends."""
    exe = Path(sys.executable).with_name("pythonw.exe"); return subprocess.Popen([str(exe if exe.exists() else sys.executable), "-m", module], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x00000208, close_fds=True)      # detached, own group
def ensure():
    """Makes sure somebody waits for the phone after Glide is closed. A second one leaves at once."""
    if not held(ME): spawn("glide.dormant")

LOG = ROOT / "logs" / "dormant.log"
def note(*a):
    """Its own small file: glide.log belongs to Glide."""
    try:
        LOG.parent.mkdir(exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 200_000: LOG.write_text("".join(LOG.read_text("utf-8").splitlines(True)[-500:]), "utf-8")
        with open(LOG, "a", encoding="utf-8") as f: print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, file=f)
    except (OSError, ValueError): pass

# -- the door -----------------------------------------------------------------------
class Door:
    """The port, only while Glide is closed."""
    def __init__(self, keys=None, host="0.0.0.0", port=None, start=lambda: spawn("glide"), running=lambda: held(GLIDE), allowed=None):
        self.make_keys, self.host, self.want_port, self.start, self.running = keys or Keys, host, port, start, running; self.allowed = allowed or (lambda: config.load())
        self.keys = self.server = self.udp = self.web = self.child = None; self.port, self.at_door, self.inside, self.trouble, self.waking = 0, 0, set(), "", False
    def busy(self):
        """Is Glide there, or on its way? Then the port is its own."""
        if self.child and self.child.poll() is not None: self.child = None
        return self.waking or bool(self.child) or self.running()
    async def step(self):
        """Once a second: opens or closes the door as needed."""
        cfg = self.allowed(); shut = not cfg["phone"] or self.busy()
        if shut and self.server: self.close(); note("closed:", "Glide is running" if cfg["phone"] else "phones are not allowed")
        elif not shut and not self.server:
            try: await self.open(self.want_port if self.want_port is not None else cfg["phone_port"]); self.trouble = ""
            except OSError as e:
                if str(e) != self.trouble: self.trouble = str(e); note("cannot open:", e)       # tried again in a second, written down once
    async def open(self, port):
        self.keys = self.make_keys()
        if not self.keys.phones: return             # nobody could come in: new phones are let in by Glide itself, with a code
        self.server = await asyncio.start_server(self.come, self.host, port, ssl=self.keys.context(), ssl_handshake_timeout=8, ssl_shutdown_timeout=2, limit=BIGGEST * 2); self.port = self.server.sockets[0].getsockname()[1]
        try: self.udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(lambda: Hello(self), local_addr=(self.host, self.port))
        except OSError as e: note("cannot be found by itself, only by address:", e)
        try: self.web = await Web(self.come, Gate(self.keys, self.watch)).open(port and self.port + 1)
        except OSError as e: note("no iPhone app:", e)
        note("waiting on port", self.port)
    def close(self):
        s, u, h, self.server, self.udp, self.web = self.server, self.udp, self.web, None, None, None; s and s.close(); u and u.close(); h and h.close(); [w.transport.abort() for w in list(self.inside)]
    async def come(self, r, w):
        ip = (w.get_extra_info("peername") or ("",))[0]
        if not near(ip) or self.at_door >= 6 or len(self.inside) >= 12: return w.transport.abort()
        self.at_door += 1; self.inside.add(w)
        try:
            try:
                kind, data = await asyncio.wait_for(read(r, 4096), 10); m = json.loads(data) if kind == "J" else {}
                if m.get("t") != "hello" or not self.keys.knows(m.get("id"), m.get("token")):
                    await asyncio.sleep(1); note("turned away", ip); w.write(pack({"t": "no", "why": "code" if m.get("t") == "pair" else "unknown"})); await w.drain(); return
                name = self.keys.phones[str(m["id"])]["name"]
            finally: self.at_door -= 1
            # "asleep" is for the first version of the app: it says "Talk to wake it", and talking does
            w.write(pack({"t": "ok", "dormant": True, "doing": "asleep", "w": pixels(0), "h": pixels(1), "pc": socket.gethostname(), "at": addresses(), "port": self.port}))
            while True:
                kind, data = await asyncio.wait_for(read(r), 12)            # it says something every 3 s
                if kind != "J": continue
                m = json.loads(data); t = m.get("t")
                if t == "ping": w.write(pack({"t": "pong", "at": m.get("at")}))
                elif t == "wake" or t == "talk" and m.get("on") or t == "ask": return await self.wake(name, w)
        except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, TimeoutError): pass
        finally: self.inside.discard(w); w.close()
    async def watch(self, m):
        """What the Apple Watch gets while Glide is closed. What it asked for is not kept: Glide needs a while, and they may have done it themselves by then."""
        if m.get("do") not in ("ask", "next", "state", "answer", "stop", "wake"): return None
        if m["do"] not in ("ask", "wake"): return say("asleep", "Glide is closed on the PC")
        self.starting = asyncio.create_task(self.wake("the watch", None)); return say("waking", "Glide is starting. Ask again in about 20 seconds")
    async def wake(self, name, w):
        """w: the phone to tell, or None for the watch, whose answer still has to get out before the door closes."""
        if self.busy(): return
        self.waking = True          # from here on nobody opens the door again until Glide is gone
        try:
            note("woken by", name)
            if w: w.write(pack({"t": "waking"})); await asyncio.wait_for(w.drain(), 3)
            await asyncio.sleep(.15 if w else .5)
        except (OSError, TimeoutError): pass        # it asked, that is enough
        self.close()
        try: self.child = self.start()
        except OSError as e: note("Glide did not start:", e)
        finally: self.waking = False
    async def run(self):
        while True:
            try: await self.step()
            except Exception as e: note("BUG:", type(e).__name__, e)         # it must outlive everything: nobody is there to start it again
            await asyncio.sleep(1)

def pixels(i): return ctypes.windll.user32.GetSystemMetrics(i)

def main():
    mutex = k32.CreateMutexW(None, False, ME)
    if ctypes.get_last_error() == 183: return 0
    try: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError): pass
    note("started"); loop = asyncio.SelectorEventLoop(); asyncio.set_event_loop(loop); loop.run_until_complete(Door().run()); return mutex and 0

if __name__ == "__main__": sys.exit(main())
