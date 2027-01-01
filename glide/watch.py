"""The Apple Watch's way in: small questions and answers over HTTPS at /watch, through web.py. watchOS gives ordinary apps nothing that stays open, so
the watch asks, and Glide waits a little with its answer.

The watch has a secret of its own (only its hash is kept), sent in the header `Glide-Watch`. It never takes the phone's place.
Every request is a POST with JSON: {"do": "ask", "text": ..., "once": ...} | {"do": "state", "job": ...} | {"do": "answer", "question": ..., "answer": "yes"} | {"do": "stop"} | {"do": "wake"}
The Shortcut needs only two of them: "ask", and then {"do": "next", "job": ..., "question": ..., "answer": ...} for as long as "more" is "yes": it answers if there is a question, and otherwise waits.
Every answer has "doing" (busy, ask, done, answer, error, stopped, idle, asleep, waking, late, no) and "text", something to show; "job", "question" and "more" are always there, so a Shortcut has nothing to check. Only the standard library here: dormant.py uses it too."""
import asyncio, collections, json, secrets, threading, time

BODY, WAIT, QUIET, A_MINUTE, AT_ONCE = 16 * 1024, 20, 3, 60, 4        # longest request; seconds until "still working"; seconds without a sign after which it counts as over; requests; how many may wait
def say(doing, text, job="", **more): return {"doing": doing, "text": text[:1500], "job": job, "question": "", "more": "yes" if doing in ("busy", "ask") else "no", **more}

class Gate:
    """Who may ask, and how much. do(m) gives the answer."""
    def __init__(self, keys, do): self.keys, self.do, self.times, self.wrong = keys, do, collections.deque(), 0
    async def visit(self, r, how, h):
        """(status, answer) for one request; h: its headers."""
        if "origin" in h: return "403 Forbidden", say("no", "Web pages may not use this")
        if how != "POST": return "405 Method Not Allowed", say("no", "Set Method to POST")
        if not self.keys.knows_watch(h.get("glide-watch", "")):
            if self.wrong >= AT_ONCE: return "429 Too Many Requests", say("no", "Too many tries")
            self.wrong += 1
            try: await asyncio.sleep(1)
            finally: self.wrong -= 1
            return "401 Unauthorized", say("no", "Glide does not know this watch. Make a new code in Glide on the iPhone: More, Apple Watch")
        now = time.monotonic()
        while self.times and now - self.times[0] > 60: self.times.popleft()
        if len(self.times) >= A_MINUTE: return "429 Too Many Requests", say("no", "Too many requests. Wait a minute")
        self.times.append(now); n = h.get("content-length", "")
        if not (n.isascii() and n.isdigit()) or "transfer-encoding" in h: return "411 Length Required", say("no", "The request has no length")
        if len(n) > 9 or int(n) > BODY: return "413 Content Too Large", say("no", "That is too long")
        try: m = json.loads(await asyncio.wait_for(r.readexactly(int(n)), 10))
        except (ValueError, RecursionError): m = None
        out = await self.do(m) if isinstance(m, dict) else None
        if not self.keys.knows_watch(h["glide-watch"]): return "401 Unauthorized", say("no", "This watch was removed")        # while it waited
        return ("200 OK", out) if out else ("400 Bad Request", say("no", "Glide did not understand the request"))

class Job:
    """One thing the watch asked for."""
    def __init__(self): self.id, self.task, self.begun, self.sign, self.doing, self.text, self.said, self.title = "j" + secrets.token_hex(4), None, False, time.monotonic(), "busy", "", "", ""
    def end(self, doing, text): self.doing, self.text = doing, text

class Wrist:
    """The watch, while Glide runs."""
    def __init__(self, agent): self.agent, self.lock, self.jobs, self.once, self.waiting, self.replied = agent, threading.Lock(), collections.OrderedDict(), {}, 0, None
    async def do(self, m):
        what, a = m.get("do"), self.agent
        if what == "ask": return await self._ask(str(m.get("text") or "").strip()[:4000], str(m.get("once") or "")[:100])
        if what == "next":
            if m.get("question") and m.get("answer") and (out := await self._answer(str(m["question"]), m["answer"])): return out
            what = "state"          # nothing to answer, or not understood: then the question comes again
        if what == "state":
            j = self.jobs.get(str(m["job"])) if m.get("job") else next(reversed(self.jobs.values()), None)
            return await self._wait(j) if j else say("late", "Glide does not know that request any more") if m.get("job") else self._now()
        if what == "answer": return await self._answer(str(m.get("question") or ""), m.get("answer"))
        if what == "stop": a.stop_all(); return say("stopped", "Stopped")
        if what == "wake": a.wake(); return self._now()

    async def _ask(self, text, once):
        from . import intent as I, log           # not for dormant.py
        a = self.agent
        if not once: return None
        if not text: return say("error", "I didn't hear anything")
        with self.lock: j = self.jobs.get(self.once.get(once))
        if j: return await self._wait(j)            # the same request again, because its answer got lost: it must not be done twice
        if once in self.once: return say("late", "Glide does not know that request any more")
        if a.gone: return say("error", "Glide is closing")
        if (q := self._question()) and not I.is_stop(text): return dict(q, text="Answer this first, then ask again: " + q["text"])       # new words must not count as an answer to it
        j = Job()
        with self.lock:
            self.jobs[j.id] = j; self.once[once] = j.id
            while len(self.jobs) > 20: self.jobs.popitem(last=False)
            while len(self.once) > 500: self.once.pop(next(iter(self.once)))
        def go():
            try: a.command(text)
            except Exception as e:
                log.oops(e)
                with self.lock: return j.end("error", "Something went wrong inside Glide. The reason is in glide.log")
            with a.lock: t = next((x for x in reversed([*a.tasks, *a.waiting])), None)
            with self.lock: j.task, j.begun, j.sign = getattr(t, "id", None), True, time.monotonic()
        threading.Thread(target=go, daemon=True, name="watch").start(); return await self._wait(j)

    async def _answer(self, about, v):
        q = self._question()
        if not q or q["question"] != about: return say("late", "That question is over, so your answer was not used")
        if q["kind"] == "yesno": v = {"yes": True, "no": False}.get(v.strip().lower() if isinstance(v, str) else None)
        else: v = v.strip()[:4000] if isinstance(v, str) else None
        if v is None or v == "": return None
        if not self.agent.reply(v, about): return say("late", "That question is over, so your answer was not used")
        self.replied = about; j = next(reversed(self.jobs.values()), None); return await self._wait(j) if j and j.doing == "busy" else say("done", "Answered")

    def _question(self):
        """What Glide waits for, or None."""
        a = self.agent
        with a.lock: q = a.question and a.about != self.replied and say("ask", a.asking, question=a.about, kind=a.question)
        return q or None
    def _now(self):
        a = self.agent; return self._question() or (say("busy", "Working") if a.tasks else say("asleep", "Glide is asleep") if a.asleep else say("idle", "Glide is ready"))
    def _state(self, j):
        q = self._question(); quiet = not q and not self.agent.tasks
        with self.lock:
            if j.doing == "busy" and quiet and j.begun and time.monotonic() - j.sign > QUIET: j.end("done", j.said or "Glide got it")       # scrolling, for example, does not say when it is over
            if j.doing != "busy": return say(j.doing, j.text, job=j.id)
            return dict(q, job=j.id) if q else say("busy", "Still working" + (": " + j.title if j.title else ""), job=j.id)
    async def _wait(self, j):
        end = time.monotonic() + (WAIT if self.waiting < AT_ONCE else 0); self.waiting += 1
        try:
            while (s := self._state(j))["doing"] == "busy" and time.monotonic() < end: await asyncio.sleep(.1)
            return s
        finally: self.waiting -= 1

    ENDS = {"stopped": ("stopped", "Stopped"), "asleep": ("asleep", "Glide is asleep"), "bye": ("asleep", "Glide is closed")}
    def news(self, name, k):
        """Every event of Glide. One that belongs to another task than the watch's is not for it."""
        if name not in ("thinking", "acting", "title", "say", "answer", "error", "done", "answered", *self.ENDS): return
        t = str(k.get("text") or "")
        with self.lock:
            for j in self.jobs.values():
                if j.doing != "busy" or None not in (j.task, k.get("task")) and j.task != k["task"]: continue
                j.sign = time.monotonic()
                if name == "title": j.title = t
                elif name == "say": j.said = t
                elif name in ("answer", "error"): j.end(name, t or "Done")
                elif name == "done": j.end("done", j.said or "Done")
                elif name in self.ENDS: j.end(*self.ENDS[name])
