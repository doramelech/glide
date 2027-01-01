"""The iPhone's way in. It serves the web app in phone/web/ and turns its WebSocket into the same messages that the Android app sends.

Only this PC itself can reach it (127.0.0.1). `tailscale serve` stands in front: it brings the user's own devices here with a real certificate, which Safari
wants before it gives out the microphone. A phone still needs a code from this PC and then its secret, as in remote.py. Only the standard library here."""
import asyncio, base64, hashlib, json, struct
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent.parent / "phone" / "web"
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/gestures.js": ("gestures.js", "text/javascript; charset=utf-8"),
         "/sound.js": ("sound.js", "text/javascript; charset=utf-8"), "/mic-worklet.js": ("mic-worklet.js", "text/javascript; charset=utf-8"), "/sw.js": ("sw.js", "text/javascript; charset=utf-8"), "/manifest.json": ("manifest.json", "application/manifest+json"), "/icon.png": ("icon.png", "image/png")}
SAFE = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
BIGGEST, MOST = 64 * 1024, 24         # longest message; most connections at once

def ours(host):
    """The names this is reached by. Another name means a strange web page that points at this PC."""
    h = urlsplit("//" + host).hostname or ""; return h in ("localhost", "127.0.0.1") or h.endswith(".ts.net")

class Reader:
    """WebSocket messages, read as if they came from the plain connection: 4 bytes length, then the message."""
    def __init__(self, r, w): self.r, self.w, self.b = r, w, b""
    async def readexactly(self, n):
        while len(self.b) < n: m = await self._message(); self.b += struct.pack(">I", len(m)) + m
        out, self.b = self.b[:n], self.b[n:]; return out
    async def _message(self):
        all_ = b""
        while True:
            a, b = await self.r.readexactly(2); op, n = a & 15, b & 127
            if a & 0x70 or not b & 128: raise ValueError("not a browser's message")
            if n == 126: n, = struct.unpack(">H", await self.r.readexactly(2))
            elif n == 127: n, = struct.unpack(">Q", await self.r.readexactly(8))
            if len(all_) + n > BIGGEST or op >= 8 and n > 125: raise ValueError("message too long")
            mask = await self.r.readexactly(4); d = await self.r.readexactly(n)
            if n: d = (int.from_bytes(d, "little") ^ int.from_bytes((mask * (n // 4 + 1))[:n], "little")).to_bytes(n, "little")
            if op == 8: raise EOFError("closed by the phone")
            if op == 9: self.w.raw(10, d)
            if op >= 8: continue
            all_ += d
            if a & 128: return all_

class Writer:
    """Each write is one whole message; its length goes into the WebSocket's own header. The rest is the ordinary writer."""
    def __init__(self, w, key): self.w, self.key = w, key          # key: what the code is tied to, in place of the certificate that a web page cannot see
    def __getattr__(self, n): return getattr(self.w, n)
    def raw(self, op, d):
        n = len(d); self.w.write(bytes([128 | op]) + (bytes([n]) if n < 126 else struct.pack(">BH", 126, n) if n < 65536 else struct.pack(">BQ", 127, n))); self.w.write(d)
    def write(self, b): self.raw(2, b[4:])
    def close(self):
        if not self.w.is_closing(): self.raw(8, struct.pack(">H", 1000))
        self.w.close()

class Web:
    """come(r, w): whoever lets phones in, remote.Phone or dormant.Door. gate: the same for the Apple Watch (watch.py)."""
    def __init__(self, come, gate=None): self.come, self.gate, self.server, self.port, self.inside = come, gate, None, 0, set()
    async def open(self, port): self.server = await asyncio.start_server(self._visit, "127.0.0.1", port, limit=BIGGEST * 2); self.port = self.server.sockets[0].getsockname()[1]; return self
    def close(self): self.server and self.server.close(); [w.transport.abort() for w in list(self.inside)]
    async def _visit(self, r, w):
        if len(self.inside) >= MOST: return w.transport.abort()
        self.inside.add(w)
        try:
            head = (await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 10)).decode("latin-1").split("\r\n"); how, path, _ = head[0].split(" ")
            h = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in head[1:] if x)}; host = h.get("host", ""); path = path.partition("?")[0]
            if not ours(host) or "tailscale-funnel-request" in h: return await self._answer(w, "403 Forbidden")         # funnel: from the open internet, never
            if path == "/link" and h.get("upgrade", "").lower() == "websocket": return await self._link(r, w, h, host)
            if path == "/watch" and self.gate: status, m = await self.gate.visit(r, how, h); return await self._answer(w, status, json.dumps(m, ensure_ascii=False).encode(), "application/json; charset=utf-8")
            if how not in ("GET", "HEAD") or path not in FILES: return await self._answer(w, "404 Not Found")
            name, kind = FILES[path]; await self._answer(w, "200 OK", (HERE / name).read_bytes(), kind, how == "HEAD")
        except (OSError, EOFError, ValueError, TimeoutError, asyncio.LimitOverrunError): pass
        finally: self.inside.discard(w); w.close()
    async def _answer(self, w, status, body=b"", kind="text/plain", bare=False):
        w.write((f"HTTP/1.1 {status}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\nConnection: close\r\nCache-Control: no-cache\r\nX-Content-Type-Options: nosniff\r\n"
                 f"Referrer-Policy: no-referrer\r\nContent-Security-Policy: {SAFE}\r\n\r\n").encode() + (b"" if bare else body)); await w.drain()
    async def _link(self, r, w, h, host):
        origin, key = h.get("origin", ""), h.get("sec-websocket-key", "")
        if urlsplit(origin).netloc != host or not key: return await self._answer(w, "403 Forbidden")          # only our own page may talk to us
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        w.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
        out = Writer(w, origin); await self.come(Reader(r, out), out)
