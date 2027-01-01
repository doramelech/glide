"""Turns what was said into tasks and runs up to two at once.
Each task thinks on its own; the mouse and keyboard are taken in turns."""
import itertools, json, re, secrets, threading, time
from datetime import date
from . import brain as B, chats as C, desktop as D, intent as I, safety as S
from . import config
from .config import ROOT
from .job import Job, PATIENCE, look, tidy, unfinished
from .shortcuts import Shortcuts
from .log import log as note_down, oops, show as show_live, task as log_task

class Chat:
    """What a task knows about the chat it is writing in."""
    def __init__(self): self.title, self.hwnd, self.search, self.told = "", 0, False, set()       # title: as Claude read it in this reply; search: a search box was clicked; told: titles it was already warned about

class Task:
    ids = itertools.count(1)
    def __init__(self, text, note=""):       # note: what already happened
        self.id, self.text, self.note = next(Task.ids), text, note
        self.stop, self.extra, self.hwnd = threading.Event(), [], 0
        self.changed = False        # they corrected themselves: drop the rest of the current steps
        self.talking = False        # the user is still in the middle of this sentence
        self.drew = self.trouble = False; self.checks, self.els, self.steps = 0, [], []      # steps: what was done, in words
        self.acted, self.term, self.wins = False, False, []     # term: last clicked into a terminal; wins: the open windows Haiku was shown
        self.born = time.monotonic()
        self.named = self.spoke = False     # named: they called it by its name; spoke: it put comments on the screen
        self.after = ""         # sleep or quit once this is finished
        self.job, self.rounds, self.fails, self.paused = Job(), 0, 0, False      # fails: times Claude broke off; paused: this round it waited
        self.strong = False         # the stronger Claude has it
        self.pushed, self.dead, self.renewed = 0, 0, 0      # times it wanted to hand the job back and was sent on; the same without doing anything in between; fresh starts after getting stuck
        self.pid = 0            # only for saved shortcuts: whose window hwnd is
        self.chat = Chat(); self.end, self.wrong = "error", []      # for the log: how it ended, what went wrong
        self.asked, self.said = 0, text     # said: every word of the user's, for the safety check

class Agent:
    MAX = 2
    RENEW = 28      # rounds in one conversation; then a fresh one takes over, or old screenshots would fill it up and eat the plan
    def __init__(self, cfg, ui, apps=None, hands=None, user=None, make_brain=None, judge=None):
        self.cfg, self.ui = cfg, ui
        self.user = user or D.User(self.stop_all)
        self.hands = hands or D.Hands(self.user, lambda x, y: ui("glide", x=x, y=y), lambda what: ui("press", what=what))
        self.gone = False       # said goodbye: nothing new may start
        self.asleep = False     # told to stop listening: only its name or 'wake up' gets through
        self.apps = apps or I.Apps(D.start_apps(), D.window_of)
        self.read = config.changed(); self.saved = Shortcuts(cfg["voice_shortcuts"]); self.halts = set()        # halts: one for every saved shortcut that is running now
        for p in self.saved.problems: note_down("settings.json:", p); ui("error", text=p)
        self.lock, self.tasks, self.waiting = threading.RLock(), [], []
        self.early, self.partial, self.mine, self.live, self.judging, self.judged, self.chatter = {}, {}, {}, {}, set(), {}, 0      # chatter: sentences in a row that were not for us
        self.draft, self.known = None, set()        # draft: (whose chat, when) for text that was typed but not sent; known: (name they say, name in the app) that turned out to be the same person
        self.tool = ""          # last tool picked in Paint; it stays picked between tasks
        self.kept = None        # (brain, when, steps): the last conversation, so a follow-up remembers all of it
        self.recent = []        # [(when, what the user asked, how it ended)]
        self.began, self.last = {}, 0.0     # when each sentence began; when the last command ended
        self.writing = 0.0      # until when the next words may be more of the text they were dictating
        self.follow = 0.0       # until when the next words are taken as a follow-up to what was just done
        self.alts, self.also = {}, {}       # the same words heard as the other language: by sentence, and by command
        self.peek, self.peeking, self.over = None, False, 0.0       # peek: the screen as it was while they were talking; over: when the last sentence ended
        self.asking = self.about = ""; self.question, self.answer, self.answered = None, None, threading.Event()        # about: a new name for every question
        self.ask_lock = threading.Lock()
        self.day = str(date.today()); self.attend = 0.0      # attend: until when the next words are for us, after just "Hey Claude"
        self.file = ROOT / "usage.json"; self.used = self._load_usage()
        own = ("The user's own standing instructions: " + cfg["custom_instructions"]) if cfg["custom_instructions"] else ""; sysmsg = B.SYSTEM.format(w=D.SHOT_W, h=D.SHOT_H, extra=own)
        self.make = make_brain or (lambda: B.Brain(cfg, sysmsg if cfg["strong_model"] else B.no_hard(sysmsg), self._usage).prime())
        big = B.STRONG.format(w=D.SHOT_W, h=D.SHOT_H, extra=own)
        self.make_big = make_brain or (lambda: B.Brain(dict(cfg, model=cfg["strong_model"], effort=cfg["strong_effort"]), big, self._usage))        # not primed: that would cost plan for nothing on most days
        self.big, self.big_lock = None, threading.Lock(); self._warm_big()
        self.spare, self.making = [], 0; [self._warm() for _ in range(self.MAX)]   # Claude Code needs ~8 s to start, so keep some ready
        self.judge = judge; self.listen(cfg["listen_mode"])

    def listen(self, mode):
        """all | smart | name"""
        self.cfg["listen_mode"] = mode
        if mode == "smart" and not self.judge: self.judge = B.Judge(self.cfg, self._usage)

    # -- usage ----------------------------------------------------------------
    def _load_usage(self):
        try: d = json.loads(self.file.read_text()); return d["tokens"] if d["day"] == str(date.today()) else 0
        except (OSError, ValueError, KeyError): return 0
    def _usage(self, u):
        n = sum(u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        with self.lock:
            if self.day != str(date.today()): self.day, self.used = str(date.today()), 0
            self.used += n; self.file.write_text(json.dumps({"day": str(date.today()), "tokens": self.used}))
        self.ui("usage", tokens=self.used)

    def _full(self):
        """Why no more can be asked of Claude now, or None."""
        cap = self.cfg["daily_token_limit"]
        return B.used_up(self.cfg) or (f"The daily limit in settings.json ({cap:,} tokens) is reached" if cap and self.used >= cap else None)

    def _warm(self):
        with self.lock: self.making += 1
        def go():
            try: b = self.make()
            except Exception as e: self.ui("error", text=str(e)); return
            finally:
                with self.lock: self.making -= 1
            with self.lock:
                if len(self.spare) < self.MAX: self.spare.append(b); return
            b.close()
        threading.Thread(target=go, daemon=True).start()
    def _warm_big(self):
        def go():
            with self.big_lock:
                if not self.cfg["strong_model"] or self.big or self.gone: return
                try: b = self.make_big()
                except Exception as e: return oops(e)
                if self.gone: b.close()
                else: self.big = b
        threading.Thread(target=go, daemon=True).start()
    def _brain(self, strong=False):
        if strong:
            with self.big_lock: b, self.big = self.big, None
            self._warm_big()
            return b if b and not (getattr(b, "p", None) and b.p.poll() is not None) else self.make_big()
        b = None; end = time.monotonic() + 15
        while not b:                    # one that is already starting beats a new one
            with self.lock: b = self.spare.pop(0) if self.spare else None; more = self.making
            if b and getattr(b, "p", None) and b.p.poll() is not None: b = None; continue
            if b or not more or time.monotonic() > end: break
            time.sleep(0.02)
        self._warm()
        return b or self.make()

    # -- hearing --------------------------------------------------------------
    def _called(self, text): return I.called(text, self.cfg["name_aliases"]) is not None
    def _strip(self, text):
        """The words without its name. When it only listens after its name, what was said to someone else before it goes too."""
        c = (I.called if self.cfg["listen_mode"] == "name" else I.strip_name)(text, self.cfg["name_aliases"]); return text if c is None else c

    def _context(self):
        now = time.monotonic(); out = [f"Front window: {json.dumps(D.foreground()['title'][:80], ensure_ascii=False)}."]
        with self.lock:
            if self.question: out.append(f"The assistant just asked the user and is waiting for the answer: {json.dumps(self.asking[:200], ensure_ascii=False)}.")
            elif self.tasks: out.append(f"The assistant is busy with: {json.dumps(self.tasks[-1].text[:200], ensure_ascii=False)}.")
            elif self.recent and now - self.recent[-1][0] < 90: w, q, a = self.recent[-1]; out.append(f"{now - w:.0f} seconds ago the assistant finished: {json.dumps(q[:150], ensure_ascii=False)} ({a[:150]}).")
        return " ".join(out)

    # -- itself: sleep, wake, leave --------------------------------------------
    def rest(self):
        self.stop_all(quiet=True); self.asleep = True; note_down("asleep"); self.ui("asleep")
    def wake(self):
        if self.asleep: self.asleep = False; self.attend = time.monotonic() + 8; note_down("awake"); self.ui("awake")
    def bye(self): self.gone = True; self.stop_all(quiet=True); note_down("bye"); self.ui("bye")
    def order(self, what):
        """quit | sleep | stop, said to the assistant about itself."""
        if what == "quit": self.bye()
        elif what == "sleep" or not self.tasks and not self.waiting: self.rest()
        else: self.stop_all()

    def _obey(self, name, v):
        """Does what one of the built-in sentences (I.ORDERS) says."""
        if name == "self": self.order(v)
        elif name == "phone": self.ui("pair")
        else: self.ui(name, on=v)       # debug, share

    def _for_me(self, uid, text):
        """yes / no / None = not known yet. Things that need no judging are answered on the spot."""
        if self.cfg["listen_mode"] == "all" or self._called(text): self.mine[uid] = "yes"
        elif self.mine.get(uid) != "yes":
            began = self.began.get(uid, time.monotonic()); smart = self.cfg["listen_mode"] == "smart"       # name only: a follow-up must at least sound like something to do
            if began < self.follow + 50 and I.goes_on(text) and self._cut_short(): self.mine[uid] = "yes"       # 'just continue', after a job that was not finished
            if began < self.attend or (smart or I.asks(text)) and (self.last and began - self.last < 1.5 or began < self.follow) or self._more_text(text, uid): self.mine[uid] = "yes"     # after "Hey Claude", a breath and then more of the same, or right after it did something
        return self.mine.get(uid)

    def other(self, uid, text):
        """What this sentence sounds like in the other language, when it is not clear which one it was."""
        self.alts = {uid: text} if text else {}
    def _also(self, text):
        a = self.also.get(I.norm(text)); return f" (in the other language it sounds like: {json.dumps(a, ensure_ascii=False)})" if a else ""
    def _known(self, text):
        """Is it something that is understood without Claude?"""
        c = self._strip(text); return bool(c and (I.is_stop(c) or next(I.orders(c), None) or self.saved.find(c) or I.shortcut(c) or I.instant(c, self.apps) or self.question and (I.is_yes(c) or I.is_no(c))))

    def _worth_judging(self, uid, text, pause):
        """Each check costs a little of the plan, and a video or a chat never stops: twice per sentence at most before it ends."""
        n = len(text.split()); at, times = self.judged.get(uid, (0, 0))
        if times >= 2 or n < (at + (2 if pause else 3) if times else 4): return False
        if self.chatter >= 3 and times: return False
        self.judged = {uid: (n, times + 1)}; return True

    def _ask_judge(self, uid, text, more=False):
        try: alt = self.alts.get(uid); ok = bool(self.judge(text + (" ..." if more else "") + (f' (or, in the other language: "{alt}")' if alt else ""), self._context()))
        except Exception as e:              # when in doubt, a sentence that sounds like a request is one
            note_down("judge failed:", e); ok = not more and I.could_be_request(text)
        note_down("for me?" , "yes" if ok else "no", "|", text, "..." if more else "")
        if ok: self.mine[uid] = "yes"; self.ui("hearing", text=text, mine=True)
        elif self.mine.get(uid) != "yes": self.mine[uid] = "no"
        return ok

    def heard_partial(self, uid, text, pause=False):
        """Called several times a second while someone speaks. pause: they just took a breath."""
        show_live("live:", text)
        prev, self.partial = self.partial.get(uid, ""), {uid: text}
        if uid not in self.began: self.began = {uid: time.monotonic()}
        if self.asleep: return
        if pause and (self.tasks or self.halts) and I.wants_stop(text) and not I.self_order(text) and not I.is_text(self._strip(text)): return self.stop_all()
        if self.question: return
        stable = text if pause else I.stable_prefix(prev, text)
        who = self._for_me(uid, text)
        if who == "yes": self._look_ahead(uid, text)
        if who == "yes" and self.cfg["listen_mode"] == "name" and self._called(text) and not self._called(stable): return       # the settled words are still the ones before its name
        if who == "yes": self.ui("hearing", text=text, mine=True); return self._advance(uid, stable, pause)
        if self.judge and self.cfg["listen_mode"] == "smart" and uid not in self.judging and self._worth_judging(uid, stable, pause) and not self._full():
            self.judging.add(uid)
            def go():
                try:
                    if self._ask_judge(uid, stable, True) and self.partial.get(uid): self._advance(uid, stable, pause)
                finally: self.judging.discard(uid)
            threading.Thread(target=go, daemon=True).start()

    def _advance(self, uid, stable, pause):
        """Starts on whatever has been said in full, while the sentence is still going."""
        cmd = self._strip(stable)
        if not cmd: return
        if I.dictation(cmd) is None and self._more_text(cmd, uid): return self.ui("dictating")
        if (at := I.dictation(cmd)) is not None:        # what comes before may start ("open WhatsApp and"); the text itself is written once, when it is complete
            self.ui("dictating"); full, cmd = cmd, cmd[:at]
            if not cmd.strip(): return
        else: full = cmd
        with self.lock:
            if uid not in self.partial: return          # the sentence ended meanwhile; heard() has it
            t = self.live.get(uid)
            if t:
                if cmd != t.text and (pause or I.parts(cmd) > I.parts(t.text)) and len(cmd) > len(t.text): t.changed |= I.changed_mind(t.text, cmd); t.text = t.said = cmd
                return
            if self.saved.begins(full): return
            hit = uid not in self.early and I.early_open(full, self.apps)
            if hit:
                self.early[uid] = hit
                threading.Thread(target=lambda: self._open(hit) or self.early.pop(uid, None), daemon=True).start()
            if not self.cfg["auto"] or self.tasks or I.instant(cmd, self.apps) or I.is_stop(cmd) or self._named(cmd): return
            rest = cmd
            if uid in self.early:
                o = I.open_target(cmd); rest = re.sub(r"^(?:and|then|ואז)\s+", "", o[1], flags=re.I) if o else cmd
            if (I.parts(rest) or len(full) > len(cmd) and full[len(cmd)] == "ו") and len(rest.split()) > 2:
                t = Task(cmd, self._opened(self.early.get(uid))); t.talking = True; self.live[uid] = t; self._start(t)

    def _opened(self, hit): return f"(You already opened {hit[1]} while they were speaking.)" if hit else ""

    def cut(self, uid):
        """They began to talk into the phone in the middle of this sentence. What was already begun on it stops, or it would wait for the rest and swallow whatever is said next."""
        with self.lock: t = self.live.pop(uid, None); self.partial.pop(uid, None); self.early.pop(uid, None)
        if t: t.stop.set()
        note_down("cut off in the middle of a sentence"); self.ui("idle")

    def heard(self, uid, text):
        """The sentence is over. text is empty when nothing could be made out after all."""
        self._reread(); self.over = time.monotonic(); self.ui("heard"); alt = self.alts.get(uid, ""); note_down("heard:", text, *(["| or:", alt] if alt else []))
        with self.lock: early, live = self.early.pop(uid, None), self.live.pop(uid, None); self.partial = {}
        if alt and not live:
            if not text.strip() or self._known(alt) and not self._known(text) or self.asleep and I.wakes(alt): text, alt = alt, text
            if self._called(alt): self.mine[uid] = "yes"
        named = self._called(text) or bool(alt) and self._called(alt)
        if alt: self.also = dict(list(self.also.items())[-9:] + [(I.norm(self._strip(text)), self._strip(alt))])
        if not text.strip() and not live: return self.ui("idle")
        if self.asleep:
            words = self._strip(text) if self._called(text) else "" if self.mine.get(uid) == "yes" else None        # "": its name was in the other version
            if words is None and not I.wakes(text): return note_down("ignored:", "asleep")
            self.wake(); text = words or ""
            if not text or I.wakes(text): return
        said = self._strip(text); more = self._more_text(text, uid)
        if (I.dictation(said) is not None or more) and not self.saved.find(said): self.writing = 0.0 if I.dictated(said) else time.monotonic() + self.WRITING
        elif said: self.writing = 0.0
        if self.question and not live:
            bare, kind, about = self._strip(text), self.question, self.asking
            if kind == "yesno" and I.is_no(bare): return self.reply(False)
            if kind == "text" or I.is_yes(bare):
                val = bare if kind == "text" else True
                if self.cfg["listen_mode"] != "smart" or not self.judge or self._for_me(uid, text) == "yes": return self.reply(val)
                def go():               # someone else's "yes" in the room must not approve anything
                    if self._ask_judge(uid, text) and self.question == kind and self.asking == about: self.reply(val)
                return threading.Thread(target=go, daemon=True).start()
        note = I.is_text(said)      # "write close yourself" is text, not an order
        for name, v in () if note else I.orders(said):
            mode = self.cfg["listen_mode"]; free = mode == "all" or (v != "stop" if name == "self" else mode == "smart")        # free: clear enough without its name
            if free or self._for_me(uid, text) == "yes": note_down("command:", text); return self._obey(name, v)
        if (self.tasks or self.halts) and (I.is_stop(said) or not note and I.wants_stop(text)): return self.stop_all()
        cmd = self._strip(text)
        if live:
            cmd = cmd or live.text
            with self.lock:
                self.last = time.monotonic(); running = live in self.tasks
                if running: live.changed |= I.changed_mind(live.text, cmd); live.text = live.said = cmd; live.talking = False; live.named |= named
            if running: note_down("added to task", live.id)
            return None if running or live.stop.is_set() else self.command(cmd, early, named)
        who = self._for_me(uid, text)
        if not cmd and who == "yes": self.attend = time.monotonic() + 8; return self.ui("hearing", text=text, mine=True)
        if cmd and (who == "yes" or self.cfg["listen_mode"] == "smart" and (self.saved.find(cmd) or I.instant(cmd, self.apps))): return self._mine(cmd, early, named)
        if self.cfg["listen_mode"] != "smart" or not self.judge or not cmd: note_down("ignored:", "its name was not said"); return self.ui("idle")
        def go():
            ok = self.mine.get(uid) == "yes" or self._ask_judge(uid, text) or self.mine.get(uid) == "yes"       # the check on its first words may answer last
            self.chatter = 0 if ok else self.chatter + 1
            self._mine(cmd, early, named) if ok else self.ui("idle")
        threading.Thread(target=go, daemon=True).start()

    def _mine(self, cmd, early, named=False): self.chatter = 0; self.attend = 0.0; self.last = time.monotonic(); self.command(cmd, early, named)

    def _more_text(self, text, uid=None):
        """A thinking pause ended the dictation too early, and this is the rest of it?"""
        began = self.began.get(uid) if uid is not None else max(self.began.values(), default=None)
        return (time.monotonic() if began is None else began) < self.writing and not self.question and not self._known(text) and not I.new_request(self._strip(text))

    def hold(self, text):
        """They paused after these words. Is there more to come? False, True (a little longer) or seconds: nobody should have to hurry while dictating."""
        cmd = self._strip(text)
        if self.asleep or self.cfg["listen_mode"] == "name" and not (self._called(text) or self.question or time.monotonic() < self.attend or self._more_text(text)): return I.unfinished(text, self.cfg["name_aliases"])
        if (self.question == "text" or I.dictation(cmd) is not None or self._more_text(text)) and not I.dictated(cmd): return self.cfg["dictation_pause"]
        return I.unfinished(text, self.cfg["name_aliases"])

    def quick(self, text):
        """True for whole commands that are safe to run without waiting to hear if more is coming."""
        named = self._called(text); cmd = self._strip(text)
        if self.saved.begins(cmd) and not I.is_stop(cmd): return self.saved.complete(cmd) and (named or self.cfg["listen_mode"] != "name")
        return I.is_stop(cmd) or not I.is_text(cmd) and bool(I.self_order(cmd)) or bool(cmd and (named or self.cfg["listen_mode"] != "name") and (I.instant(cmd, self.apps) or not self.tasks and self._named(cmd)))

    def _open(self, hit):
        try:
            self.ui("acting", text=f"open {hit[1]}", kind="open", name=hit[1])
            with self.hands.lock: was = D.launch(hit)
            note_down("opened:", hit[1], "(was open already)" if was else ""); return True
        except OSError as e: self.ui("error", text=f"{hit[1]} did not open: {e}"); return False

    def command(self, text, early=None, named=False):
        """A finished request, spoken or typed."""
        self._reread(); text = text.strip(); note_down("command:", text)
        self.wake()         # typed while asleep
        note = I.is_text(text)
        for name, v in () if note else I.orders(text): return self._obey(name, v)
        if I.is_stop(text) or not note and I.wants_stop(text) and len(text.split()) < 9: return self.stop_all()
        if self.question == "yesno": self.reply(True if "send" in self.asking.lower() and S.asked_send(text) or S.NOT_SAVE.search(self.asking) and S.NOT_SAVE.search(text) else None)       # they moved on, so do not sit waiting for the answer
        if s := self.saved.find(text): threading.Thread(target=self._saved, args=(text, s), daemon=True).start(); return
        fast = I.instant(text, self.apps)
        if fast and fast[0] == "open":
            def go():           # not on the listening thread: the mouse may be busy for a few seconds
                if early and early[1] == fast[1][1] or self._open(fast[1]): self._remember(text, "done"); self.ui("done", text="")
            threading.Thread(target=go, daemon=True).start(); return
        if not self.tasks and not self.question and (key := I.shortcut(text, D.foreground()["exe"])):
            threading.Thread(target=self._shortcut, args=(text, key), daemon=True).start(); return
        if not self.tasks and not self.question and (e := self._named(text)): threading.Thread(target=self._press, args=(text, e, named), daemon=True).start(); return
        new = I.NEW.match(text)
        with self.lock:
            if fast and not self.tasks:
                threading.Thread(target=self._scroll, args=(fast[1],), daemon=True).start(); return
            if self.tasks and not new:
                self.tasks[-1].extra.append(text); self.tasks[-1].named |= named; note_down("added to task", self.tasks[-1].id); self.ui("hearing", text=text, mine=True); return
            t = Task(text[new.end():] if new else text, self._opened(early)); t.named = named
            self._start(t)

    FOLLOW, WRITING = 10, 10         # seconds
    def _remember(self, q, a, acted=True):
        # only after something was really done: a video in the room must not keep itself in the conversation
        if acted: self.follow = time.monotonic() + self.FOLLOW
        with self.lock: self.recent = self.recent[-4:] + [(time.monotonic(), q, a)]

    def _reread(self):
        """Saved shortcuts can be changed in settings.json while Glide runs: the next sentence already uses them."""
        if (at := config.changed()) == self.read: return
        self.read = at
        try: raw = config.read().get("voice_shortcuts", [])
        except (OSError, ValueError) as e: note_down("settings.json:", e); return self.ui("error", text="settings.json has a mistake in it, so I still use the voice shortcuts from before")
        if raw == self.cfg["voice_shortcuts"]: return
        self.cfg["voice_shortcuts"] = raw; self.saved = Shortcuts(raw); note_down("voice shortcuts read again")
        for p in self.saved.problems: note_down("settings.json:", p); self.ui("error", text=p)

    def _saved(self, text, s):
        """Runs a saved shortcut from its first step to its last. An app that does not open does not hold up the rest, only the keys and text that were meant for it."""
        t = Task(text); did, bad, lost, broke = [], [], False, False       # t: never in self.tasks, it only carries what _act needs; lost: the window for the next keys is not there; broke: a key or text failed
        with self.lock:
            if self.gone: return
            self.halts.add(t.stop)
        try:
            note_down("shortcut:", s["name"]); acts = s["steps"]
            for i, a in enumerate(acts):
                if a["do"] == "spawn": break        # always the last one
                if a["do"] == "wait": t.stop.wait(a["s"]); continue
                if t.stop.wait(0.3 if i else 0): break        # a breath in between, or Windows mixes up which window comes to the front
                keys = a["do"] != "open"; then = next((x["do"] for x in acts[i + 1:] if x["do"] != "wait"), "")
                if keys and lost: bad.append(S.describe(a)); continue
                try: p = self._step(t, a, then in ("key", "type"))
                except D.Stopped: break
                except (S.Refused, D.Interrupted, ValueError, OSError) as e: p = str(e)
                if p: note_down("shortcut problem:", S.describe(a), "|", p)
                (bad if p else did).append(S.describe(a)); lost = bool(p); broke = lost and keys
                if broke: break        # the rest would land in the wrong place
        finally:
            with self.lock: self.halts.discard(t.stop)
        halted = t.stop.is_set()
        self._remember(text, f"saved shortcut {s['name']}: " + ("the user stopped it; " if halted else "") + "; ".join(["did " + x for x in did] + ["could not " + x for x in bad]), bool(did))
        if halted: return
        if bad: self.ui("error", text=f"{s['name']}: could not {', '.join(bad)}", task=t.id)
        if acts[-1]["do"] == "spawn" and not broke: self._start(Task(acts[-1]["text"]))         # Claude can see for itself that an app is missing
        elif not bad: self.ui("done", text="", task=t.id)
    def _step(self, t, a, keys_next):
        """One step of a saved shortcut, with the same checks as Claude's own steps. Returns what went wrong, or None. keys_next: the window must really be there before the next step."""
        if a["do"] != "open":
            win = D.foreground(); own = a["do"] == "key" and "win" in S.order(a["key"]).split("+")
            if t.hwnd and win["pid"] == t.pid: t.hwnd = win["hwnd"]         # a new window of the same program: ctrl+n
            if a["do"] == "key" and "+" in a["key"] and win["hwnd"]: t.els = D.elements(win["hwnd"])        # a key may belong to a button that needs a yes
            p = self._act(t, a, win, 1 if t.hwnd else 0)
            if p and p.startswith("Did: "): p = None            # another program came up because of this key, and the next steps were written for that
            t.pid = D.foreground()["pid"]
            if own: t.hwnd = 0          # Windows' own keys bring up something new on purpose
            return p
        hit = self._place(a["what"], 0.9)
        if not hit: return "there is no such app"
        before = D.foreground()
        if not self._open(hit): return "it did not open"
        t.hwnd = 0
        if not keys_next: return None
        began = time.monotonic()
        while not self._in_front(hit, before, time.monotonic() - began):
            if time.monotonic() - began > self.APPEAR: return "its window did not come to the front"
            if t.stop.wait(0.05): raise D.Stopped
        if t.stop.wait(0.3): raise D.Stopped          # the cursor gets into its text box a moment after the window is there
        f = D.foreground(); t.hwnd, t.pid = f["hwnd"], f["pid"]; return None
    APPEAR, UNSURE = 15, 3     # seconds an app may take to show its window; until a new window that cannot be told by its name is taken for it
    def _in_front(self, hit, before, waited):
        """Is what was just opened the window in front? A web page may come up as a new tab in the browser that was there already."""
        f = D.foreground(); new = f["hwnd"] != before["hwnd"]
        if not f["hwnd"] or f["pid"] == D.ME: return False
        if hit[0] == "site" and f["exe"] in I.BROWSERS and (new or f["title"] != before["title"]): return True
        if hit[0] == "app" and (w := D.window_of(hit[1])): return w["hwnd"] == f["hwnd"]
        return new and waited > self.UNSURE
    def _place(self, w, cutoff=0.7):
        """What to open for these words: a web address as it is, otherwise an app or a site by name."""
        w = w.strip(); return ("site", w, w) if re.fullmatch(r"https?://[^\s\"'<>]+", w) else self.apps.find(w, cutoff)

    def _scroll(self, way):
        self.ui("acting", text=f"scroll {way}", kind="scroll")
        with self.hands.lock: self.hands.scroll(way)
        self.ui("idle")

    def _shortcut(self, text, key):
        """'press enter', 'copy', 'close the tab': no need to think about it. Anything unusual goes to Haiku after all."""
        with self.hands.lock:
            with self.lock:
                if self.tasks: self.tasks[-1].extra.append(text); return         # a task began meanwhile; it must know about this key
            win = D.foreground(); owner = next((e["name"] for e in D.elements(win["hwnd"]) if e.get("keys") == key), "") if "+" in key and win["hwnd"] else ""
            try: ok = win["hwnd"] and win["pid"] != D.ME and not self._right_chat({"do": "key", "key": key}, win, foc := D.focused(), text, Chat()) and not S.check({"do": "key", "key": key}, win, None, foc, said=text, owner=owner)
            except S.Refused: ok = False
            if ok:
                try: self.ui("acting", text="press " + key, kind="key"); self.hands.press(key); self._chat_after({"do": "key", "key": key}, win, foc, Chat())
                except (OSError, ValueError) as e: self.ui("error", text=str(e)); return
        if ok: self._remember(text, "done (press " + key + ")"); self.ui("done", text="")
        else: self._start(Task(text))

    def _named(self, text):
        """'click Save' when there is exactly one Save in the list that was read while they were talking."""
        s = self.peek; w = I.click_target(text)
        if not s or not w or time.monotonic() - s["at"] > 8: return None
        hit = [e for e in s["els"] if I.norm(e["name"]) == w]
        return dict(hit[0], hwnd=s["front"]["hwnd"]) if len(hit) == 1 and hit[0]["kind"] != "field" else None
    def _press(self, text, e, named):
        """Clicks it at once, if it is really still there and harmless. Anything else goes to Haiku after all."""
        ok = False; a = {"do": "click", "x": e["x"], "y": e["y"], "label": e["name"], "el": e, "term": False}
        with self.hands.lock:
            stop = threading.Event()
            try: self.hands.wait_for_user(stop)         # before the checks: the page may change meanwhile
            except D.Stopped: return
            win = D.foreground(); under = D.at_point(e["x"], e["y"])
            if win["hwnd"] == e["hwnd"] and win["pid"] != D.ME and under and I.norm(under["name"]) == I.norm(e["name"]) and not D.is_ours(e["x"], e["y"]) and D.window_at(e["x"], e["y"])["pid"] == win["pid"]:
                try: ok = not (C.is_chat(win) and C.SEND.match(e["name"])) and not S.check(a, win, under, None, False, text, "")
                except S.Refused: pass
            if ok:
                try: self.ui("acting", text="click " + e["name"], kind="click"); self.hands.click(e["x"], e["y"], stop)
                except (OSError, D.Stopped) as x: self.ui("error", text=str(x)); return
        if ok: note_down("clicked:", e["name"]); self._remember(text, f"done (click {e['name']})"); self.ui("done", text="")
        else: t = Task(text); t.named = named; self._start(t)

    def _start(self, t):
        with self.lock:
            if self.gone: return
            if len(self.tasks) >= self.MAX: self.waiting.append(t); return
            self.tasks.append(t)
        threading.Thread(target=self._run, args=(t,), daemon=True, name=f"task-{t.id}").start()

    def stop_all(self, quiet=False):
        with self.lock:
            self.waiting.clear(); ts = list(self.tasks)
            for t in ts: t.stop.set()
            busy = bool(ts or self.halts)
            for h in self.halts: h.set()
        if self.question: self.reply(None)
        if not quiet: self.ui("stopped", busy=busy)

    # -- asking ---------------------------------------------------------------
    def reply(self, v, about=None):
        """about: which question it is for. False when that one is over: a late "yes" must not approve the next one."""
        with self.lock:
            if about is not None and (about != self.about or not self.question or self.answered.is_set()): return False
            self.answer = v; self.answered.set(); return True
    def ask(self, t, text, kind, timeout=60):
        with self.ask_lock:
            if t.stop.is_set(): raise D.Stopped
            with self.lock: self.answer = None; self.answered.clear(); self.about = "q" + secrets.token_hex(4); self.asking, self.question = text, kind
            self.ui("question", text=text, kind=kind, task=t.id)
            end = time.monotonic() + timeout
            try:
                while not self.answered.wait(0.05):
                    if t.stop.is_set(): raise D.Stopped
                    if time.monotonic() > end: return None
                if t.stop.is_set(): raise D.Stopped
                return self.answer
            finally: self.question = None; self.ui("answered")

    # -- running --------------------------------------------------------------
    def _see(self, again=True):
        """Everything Claude needs to know about the screen, read at the same time."""
        f = D.foreground(); s = {"front": f, "at": time.monotonic(), "els": []}
        def side(k, fn):
            def go():
                try: s[k] = fn()
                except Exception as e: oops(e)
            x = threading.Thread(target=go, daemon=True); x.start(); return x
        a = side("els", lambda: D.elements(f["hwnd"]) if f["hwnd"] else []); s["wins"], s["foc"] = [], None
        b = side("foc", D.focused); s["still"] = D.Still(); s["img"] = D.screenshot(); s["wins"] = D.windows()[:20]; b.join(); a.join()
        return self._see(False) if again and D.foreground()["hwnd"] != f["hwnd"] else s        # another window came up meanwhile: the picture and the list must show the same one

    def _look(self, t):
        """Called with the hands lock held."""
        if len(self.tasks) > 1 and t.hwnd and D.alive(t.hwnd): D.focus(t.hwnd)
        s = self._see()
        if s["front"]["pid"] != D.ME: t.hwnd = s["front"]["hwnd"]
        return s

    def _look_ahead(self, uid, text):
        """They are talking to it: read the screen meanwhile, so that it is ready when they stop. Not sent to Claude yet: that was measured, and
        Claude was still busy with the picture when the words came (1.5 s instead of 1.0)."""
        with self.lock:
            if self.peeking or self.tasks or self.question or self.peek and time.monotonic() - self.peek["at"] < 1 or not (self._called(text) or I.asks(self._strip(text))): return
            self.peeking = True
        def go():
            try: self.peek = self._see()
            finally: self.peeking = False
        threading.Thread(target=go, daemon=True).start()

    @staticmethod
    def _good(k): return k if k and k[2] < 20 and time.monotonic() - k[1] < 240 and not k[0].closed else None

    def _ready(self, t):
        """What was read while they were talking, if the screen still looks like that."""
        end = time.monotonic() + 0.5
        while self.peeking and time.monotonic() < end: time.sleep(0.01)         # it began earlier, so it is done sooner than a new look
        s, self.peek = self.peek, None; f = D.foreground()
        if not s or t.note or len(self.tasks) > 1 or time.monotonic() - s["at"] > 6 or not f["hwnd"] or f["hwnd"] != s["front"]["hwnd"] or f["pid"] == D.ME: return None
        now = D.sample(); new = D.moved(s["still"].first, now)
        if new.sum() > 4: time.sleep(0.05); new &= ~D.around(D.moved(now, D.sample()))        # a video is playing there
        if new.sum() > 4: return None
        t.hwnd = f["hwnd"]; return dict(s, front=f, foc=D.focused(), still=D.Still(now))

    @staticmethod
    def _screen(s):
        """The screen in words."""
        f, foc = s["front"], s["foc"]
        out = f"\nFront window: {json.dumps(f['title'][:100], ensure_ascii=False)} ({f['exe']})\nKeyboard focus: {foc['kind'] + ' ' + json.dumps(foc['name'][:60], ensure_ascii=False) if foc else 'unknown'}\n"
        lst = "\n".join(f"#{e['n']} {e['kind']} {json.dumps(e['name'], ensure_ascii=False)}{' PASSWORD' if e['password'] else ''}{' [' + e['keys'] + ']' if e.get('keys') else ''}" for e in s["els"])
        return out + f"Open windows: {'; '.join(f'W{i} ' + repr(w['title'][:50]) + ' (' + w['exe'].removesuffix('.exe') + ')' for i, w in enumerate(s['wins'], 1)) or 'none'}\nElements:\n{lst or '(none readable, use pixels)'}"

    def _past(self):
        """What happened before, for a conversation that was not there. A job that was cut short stays in mind for hours: 'continue'."""
        now = time.monotonic(); out = []
        with self.lock: recent = list(self.recent)
        for w, q, a in recent:
            cut = a.startswith("NOT FINISHED")
            if now - w < (21600 if cut else 600): out.append(f"Earlier, {now - w:.0f} s ago: {json.dumps(q[:600 if cut else 200], ensure_ascii=False)} -> {a[:1500 if cut else 300]}")
        return out

    def _cut_short(self): return bool(self.recent) and (self.recent[-1][2].startswith("NOT FINISHED") or I.hands_back(self.recent[-1][2]))

    def _handover(self, t):
        """Everything a fresh conversation needs to carry on with a job."""
        out = self._past() + [f"You are taking over a job half way; the conversation so far is gone. The user asked: {json.dumps(t.said, ensure_ascii=False)}"]
        if t.steps: out.append("Already done, do not start over: " + "; ".join(tidy(t.steps)[-25:]))
        if t.job.memos: out.append("Your notes: " + " | ".join(t.job.memos))
        return out + ["Look at the screenshot and carry on from there."]

    def _run(self, t):
        b = None
        try:
            if full := self._full(): raise B.BrainError(full)
            self.ui("thinking", task=t.id, text=t.text)
            with self.lock: k, self.kept = self.kept, None
            old = self._good(k)
            if k and not old: k[0].close()
            again = I.goes_on(t.said) and self._cut_short() and self.cfg["strong_model"] and not (old and getattr(k[0], "strong", False))       # 'just continue' after it gave up: the same Claude would give up again
            if again and old: k[0].close(); old = None
            used = k[2] if old else 0; b = k[0] if old else self._brain(bool(again)); t.strong = bool(again) or bool(old) and getattr(b, "strong", False); log, sent = [], None; empty = 0      # empty: replies in a row with words but no command
            past = self._past()
            def stronger(why):
                """The stronger Claude takes the job over. False when it already has it."""
                nonlocal b, used, past, log, sent
                if t.strong or not self.cfg["strong_model"]: return False
                new = self._brain(True); b.close(); b, used, t.strong = new, 0, True; note_down(f"task {t.id}: {why}, so the stronger Claude takes over")
                if t.steps: past, log = [], self._handover(t) + log
                else: past, log, sent = self._past(), [], None
                return True
            if t.note: t.stop.wait(0.4)
            for step in range(self.cfg["max_steps"]):
                if t.stop.is_set(): raise D.Stopped
                if full := self._full(): raise B.BrainError(full)
                if used >= self.RENEW and not t.talking:
                    new = self._brain(t.strong); b.close(); b, used, past = new, 0, []; log = self._handover(t) + log; note_down(f"task {t.id}: a fresh conversation takes over")
                at = time.monotonic()
                with self.hands.lock:           # only looking, so there is no need to wait for the user's hands
                    s = self._ready(t) if step == 0 else None; early = bool(s); s = s or self._look(t)
                img, els, front = s["img"], s["els"], s["front"]; t.wins, t.els, t.still = s["wins"], els, s["still"]; used += 1; t.rounds += 1; t.paused = False; watched = t.rounds > 1 or not t.talking
                with self.lock:
                    now = (t.text, t.talking); t.changed = False
                    if now != sent: log.append(f'USER{" (still talking)" if t.talking else " (sentence finished)" if sent and sent[1] else ""}: "{t.text}"{self._also(t.text)} {t.note if sent is None else ""}'); sent = now
                    while t.extra:
                        x = t.extra.pop(0); t.said += " | " + x
                        log.append(f'USER (added or corrected; takes priority. If it is an unrelated separate job, spawn it and carry on): "{x}"{self._also(x)}')
                log = past + log; past = []
                msg = "\n".join(log + ([t.job.lines()] if t.job.todo else [])) + self._screen(s); sent_at = time.monotonic()
                log = []; self.ui("thinking", task=t.id, text=t.text)
                probs, prose = [], []
                def steps():
                    bad = False; first = True
                    for line in b.ask(msg, img, t.stop):
                        if first:
                            first = False; now = time.monotonic(); note_down("timing:", f"task {t.id} round {t.rounds}: looked {sent_at - at:.2f} s{' (while they talked)' if early else ''}, Claude {now - sent_at:.2f} s" + (f", {now - self.over:.2f} s after the words" if t.rounds == 1 and 0 < now - self.over < 60 else ""))
                        note_down(f"task {t.id} {'strong' if t.strong else 'claude'}:", line)
                        if bad: continue            # read the reply to its end, run nothing after a broken command
                        try: act = B.parse(line, els)
                        except ValueError as e:
                            if B.looks_like_command(line): bad = True; probs.append(str(e))
                            else: prose.append(line.strip())     # Haiku thinking aloud
                            continue
                        yield from B.expand(act)
                feed = steps(); acts = feed; n, before = len(log), len(t.steps)
                try:
                    if not self.cfg["auto"]:                    # Ask first: show the whole plan before doing any of it
                        acts = list(feed)
                        if t.stop.is_set(): raise D.Stopped
                        if t.extra: log.append("Nothing was done: the user spoke first."); continue
                    end = self._do(t, acts, front, log)
                    for _ in feed: pass                         # Auto acts line by line; read whatever is left
                except B.BrainError as e:                       # Claude broke off: a long job must not be lost over that
                    if t.stop.is_set(): raise D.Stopped
                    if t.fails > 1 or self._full(): raise
                    t.fails += 1; note_down(f"task {t.id}: {e}; carrying on with a fresh conversation")
                    b.close(); b = self._brain(t.strong); used, empty, past, sent = 0, 0, [], (t.text, t.talking)
                    log = self._handover(t) + (["(The user is still talking.)"] if t.talking else []) + ["The connection dropped, so the last step may or may not have happened: check first."]; continue
                if t.stop.is_set(): raise D.Stopped
                if len(t.steps) > before: t.fails = 0
                log += [f"Problem: {p}" for p in probs]
                t.trouble |= bool(probs)
                if end and end[0] == "hard":
                    end = None
                    if stronger("it is a hard one"): empty = 0; continue
                    log.append("There is nobody else to hand it to: do it yourself. Send the first command now"); continue
                # pictures and tasks where something went wrong are not over because Haiku says so without looking
                if end and (end[0] == "done" or end[0] == "answer" and t.job.left()) and not t.talking and (t.drew or t.trouble or t.job.left() or t.rounds > 4 and t.acted) and (len(t.steps) > before or not t.checks) and t.checks < 5:
                    t.checks += 1; end = None
                    if t.job.left(): log.append("Not ticked on your checklist: " + "; ".join(t.job.left()) + ". Do these, or tick them if the screenshot shows they are done.")
                    log.append(f"Not finished yet: compare the new screenshot with everything the user asked for ({json.dumps(t.said[-400:], ensure_ascii=False)}). Do whatever is missing, wrong or was undone, right now. If it is all there, reply with just: done. Only if something truly cannot be done, answer with what is missing")
                elif end and end[0] == "answer" and not t.talking and (t.steps or I.goes_on(t.said)) and I.hands_back(end[1]):       # nobody wants to say 'continue' all the time
                    t.dead = 0 if len(t.steps) > before else t.dead + 1; t.pushed += 1
                    if t.dead < (5 if I.goes_on(t.said) else 3) and t.pushed < 60:
                        end = None; note_down(f"task {t.id}: not finished, so it goes on by itself"); stronger("it was giving up"); log.append(f"Do not hand it back. The user cannot help and never wants to be told to say continue: you go on by yourself until it is done. Still wanted: {json.dumps(t.said[-400:], ensure_ascii=False)}. " + ("That way did not work, so start that part over in a completely different way, and work it out properly first (write the numbers or facts down with memo). " if t.pushed % 2 == 0 else "") + "Look at the screenshot and send the next command now")
                elif end and end[0] == "done" and t.named and not t.steps and not t.after and not t.spoke and not t.talking and not t.checks:       # silence would look like being ignored
                    t.checks += 1; end = None
                    log.append("You did nothing, but they called you by your name, so this was for you. The words were probably misheard: say them aloud, think of what they sound like in Hebrew and in English, look at the screen, and do that now. If it was only a remark (thanks, a joke, a complaint), reply with just: done. If you cannot tell what it was, answer in under 8 words what you heard and that you did not get it")
                if not end and not t.talking:
                    if t.job.round(look(img) if watched else "", t.steps[before:], t.paused) >= PATIENCE:
                        if t.renewed >= (4 if I.goes_on(t.said) else 1) or not t.steps: break
                        t.renewed += 1; t.job.stall = 0.0; t.job.seen.clear(); note_down(f"task {t.id}: stuck, so a fresh conversation tries another way")
                        if not stronger("it is stuck"): new = self._brain(t.strong); b.close(); b, used, past = new, 0, []; log = self._handover(t)
                        log += ["What was tried last went in circles. Do not repeat it: undo it if needed and take a completely different way."]; continue
                    if t.rounds == 6 and t.acted: stronger("it is taking long")
                    if t.rounds == 4 and t.acted and not t.job.todo: log.append("This is turning into a longer job. If more than two things are still missing, include todo with everything they asked for in your next reply, ticking what is done.")
                    if t.job.nudge(): log.append("You are going round in circles: this was already done on this same screen and it changed nothing. Take a completely different way now (a shortcut, the menu, search, another place). If there is none, reply with answer and say what is missing.")
                if end or len(log) > n: empty = 0
                else:                   # it often says "the form is filled in" instead of done
                    empty += 1
                    if t.talking: end = ("more", "")
                    elif empty > 1: end = ("done", "") if t.acted or not prose else ("answer", " ".join(prose)[:400])
                if end:
                    while t.talking and (t.text, True) == sent and not t.extra and not t.stop.is_set():
                        if time.monotonic() - t.born > 40: t.talking = False       # the end of the sentence never came
                        time.sleep(0.02)
                    if t.stop.is_set(): raise D.Stopped
                    with self.lock:         # nobody can add to the task between this check and its end
                        same = I.norm(t.text) == I.norm(sent[0]) and not t.extra and not t.talking
                        if same and end[0] != "more":
                            self.tasks.remove(t)
                    if t not in self.tasks:
                        t.end = end[0]
                        self._remember(t.said, end[1] or "done (" + "; ".join(t.steps[-8:]) + ")", bool(t.steps or end[1]))
                        with self.lock:
                            if not self.kept and hasattr(b, "p"): b.strong = t.strong; self.kept, b = (b, time.monotonic() - (180 if t.strong else 0), used), None       # the strong one is dear, so it stays for a minute only
                        self.ui(end[0], text=end[1], task=t.id)
                        if t.after: self.order(t.after)
                        return
                    if same: log.append("USER: (sentence finished, that was all of it. Do what is left, or done)"); sent = (t.text, False)
                elif len(log) == n: log.append("That reply had no command. If everything the user asked for is finished, reply with just: done. Otherwise reply with the next command")
            t.end = "stuck"; self._remember(t.said, unfinished(t.steps, t.job, "got stuck; go on with it only if they ask")); left = "; ".join(t.job.left())[:160]; he = I.HEB.search(t.said)
            self.ui("answer", task=t.id, text=(f"ניסיתי כמה דרכים ולא הצלחתי{': ' + left if left else ''}" if he else f"I tried several ways and could not do it{': ' + left if left else ''}"))
        except D.Stopped:
            t.end = "stopped"
            if t.steps: self._remember(t.said, unfinished(t.steps, t.job, "the user stopped it; go on with it only if they ask"))
        except B.BrainError as e:
            if t.steps: self._remember(t.said, unfinished(t.steps, t.job, str(e)[:120]))
            t.wrong.append(str(e)); note_down("error:", e); self.ui("error", task=t.id, text=str(e))
        except Exception as e:
            t.wrong.append(f"BUG {type(e).__name__}: {e}"); import traceback; traceback.print_exc(); note_down(traceback.format_exc())
            self.ui("error", task=t.id, text=f"Something went wrong: {e}")
        finally:
            if b: b.close()
            log_task(said=t.said[:600], end=t.end, seconds=round(time.monotonic() - t.born, 1), rounds=t.rounds, model=self.cfg["strong_model" if t.strong else "model"], steps=[s[:80] for s in t.steps[-40:]], problems=[p[:200] for p in t.wrong[-10:]])
            with self.lock:
                if t in self.tasks: self.tasks.remove(t)
                nxt = self.waiting.pop(0) if self.waiting and len(self.tasks) < self.MAX else None
            if nxt: self._start(nxt)

    def _do(self, t, acts, front, log):
        """Runs actions as they come in. Returns (done|answer|more, words) when Haiku says so, else None."""
        moves = ("click", "double", "right", "drag", "type", "key", "scroll", "open", "draw", "switch"); did, opened = [], None
        if not self.cfg["auto"] and (plan := [a for a in acts if a["do"] in moves]):
            if self.ask(t, ", then ".join(tidy(S.describe(a) for a in plan)).capitalize() + "?", "yesno") is not True:
                log.append("The user did not approve those steps. Do not repeat them; end with done unless there is another way they would clearly want."); return None
        said = noted = kept = False; t.chat.title = ""      # what it read last time may be old by now
        def note(x):
            if did: log.append("Done so far: " + "; ".join(tidy(did)))
            log.append(x); return None
        for a in acts:
            if t.stop.is_set(): raise D.Stopped
            if t.extra or t.changed: return note("Stopped there: the user added something.")
            do = a["do"]
            if do == "title": self.ui("title", text=a["text"][:40], task=t.id); continue
            if do == "todo": t.job.plan(a["items"]); kept = True; continue
            if do == "memo": t.job.memos = t.job.memos[-19:] + [a["text"][:300]]; kept = True; continue
            if do == "chat": t.chat.title, t.chat.hwnd = a["text"].strip(), D.foreground()["hwnd"]; kept = True; continue
            if do == "tick":
                kept = True
                if bad := t.job.tick(a["nums"]): log.append(f"There is no line {bad[0]} on the checklist")
                continue
            if do in ("sleep", "quit"):
                if not I.about_self(t.said): return note("They did not ask you to go away. Carry on with what they asked, or done.")
                t.after = do; return ("done", "")
            if do == "say": self.ui("say", text=a["text"], task=t.id); said = True; continue
            if do == "hard":
                if t.strong: continue
                if did: log.append("Done so far: " + "; ".join(tidy(did)))
                return ("hard", "")
            if do in ("done", "answer", "more"):
                if did: log.append("Done so far: " + "; ".join(tidy(did)))
                return ("answer" if do == "answer" and a["text"] else "more" if do == "more" else "done", a["text"])
            if do == "note": self.ui("note", x=a["x"], y=a["y"], w=a["w"], h=a["h"], text=a["text"]); noted = True; continue
            if do == "spawn": n = Task(a["text"]); n.said = t.said; self._start(n); log.append("Second task started."); continue
            if do == "ask":
                t.asked += 1
                if t.asked > 1 or t.talking: return note("You already asked once. Decide yourself, take the most likely meaning, and carry on." if not t.talking else "They are still talking. Do what is clear, then more.")
                r = self.ask(t, a["text"], "text", 120); t.said += " | " + (r or "")
                return note(f'USER answered: "{r}"' if r else "The user did not answer. Finish with done.")
            if do == "wait":
                if t.talking: return ("more", "")       # the words are what it is waiting for
                said = t.paused = True; until = time.monotonic() + a["s"]
                if did and a["s"] <= 2:         # what the last step brought up is often there long before that
                    t.still.wait(t.stop, a["s"], a["s"], 0.25, lambda: t.extra or t.changed)
                    if t.stop.is_set(): raise D.Stopped
                    continue
                while time.monotonic() < until and not t.extra and not t.changed:
                    if t.stop.wait(0.1): raise D.Stopped
                continue
            if not did: t.still.mark()
            if opened: return note(f"Opened {opened}. The steps after it were not run: look first, then continue.")
            if do == "draw" and front["exe"] == "mspaint.exe" and self.tool and not S.PEN.search(self.tool):
                # drawing with the fill tool floods the picture, so take the pencil first
                pen = next((e for e in t.els if S.PEN.search(e["name"])), None)
                if not pen: return note(f"The tool {self.tool!r} is still selected. Click the pencil or a brush first, then draw")
                self._act(t, {"do": "click", "x": pen["x"], "y": pen["y"], "label": pen["name"], "el": pen}, front, len(did)); did.append("click " + pen["name"])
            try: p = self._act(t, a, front, len(did))
            except (S.Refused, D.Interrupted, ValueError, OSError) as e: p = f"This step was not done ({S.describe(a)}): {e}"
            if p: note_down(f"task {t.id} problem:", p); t.wrong.append(str(p)); t.trouble |= not isinstance(p, C.Check); return note(p)
            t.steps.append(S.describe(a)); t.drew |= do == "draw"; t.trouble |= do == "key" and S.order(a["key"]) == "ctrl+z"
            did.append(S.describe(a)); t.acted = True; opened = a["what"] if do == "open" else a["label"] if do == "switch" else None
        if did: t.still.settle(t.stop); log.append("Done so far: " + "; ".join(tidy(did)))
        elif noted: t.spoke = True; return ("done", "")             # comments were all it had to say
        elif kept and not said: log.append("Noted. Carry on with the job.")
        elif said: log.append("Waited; nothing was clicked or typed in that reply.")
        return None

    def _right_chat(self, a, win, foc, said, chat):
        """A message cannot be taken back, so before typing or sending in a chat app: is this chat the one of the person they named? Returns what to check first, or None."""
        do = a["do"]; send = do == "key" and S.order(a["key"]) in C.ENTER or do == "click" and bool(C.SEND.match(a.get("label") or ""))
        if not (send or do == "type") or not C.is_chat(win): return None
        name = foc["name"] if foc else ""; owner = C.box(name); finding = bool(foc) and foc["kind"] != "document" and bool(C.SEARCH.search(name))
        if owner is None and (finding or chat.search or do == "key" and foc and foc["kind"] in ("button", "split button", "item", "link", "menu item", "tab", "tree item", "data")): return None       # looking someone up, or opening what is selected
        read = chat.title if chat.hwnd == win["hwnd"] else ""; title = owner or read; who = C.recipient(said); key = I.norm(title); did = "sent" if send else "typed"
        if who:
            if not title: return C.Check(f"Nothing was {did}: it is not clear whose chat is open, and this is for {who}. If the screenshot shows {who}'s chat, send chat \"the name at the top of it\" and then these steps again, all in one reply. Otherwise open {who}'s chat first")
            if C.same(who, title) or (I.norm(who), key) in self.known: return None
            if key in chat.told and I.norm(read) == key: self.known.add((I.norm(who), key)); return None
            chat.told.add(key); return C.Check(f"Nothing was {did}: the open chat is “{title[:60]}”, but this is for {who}. If that is someone else, open {who}'s chat first. Only if you can tell that it is the same person (a nickname), or they asked for this chat too, send chat {json.dumps(title, ensure_ascii=False)} and then these steps again, all in one reply")
        if send and title and self.draft and time.monotonic() - self.draft[1] < 600 and I.norm(self.draft[0]) != key and not (key in chat.told and I.norm(read) == key):
            chat.told.add(key); return C.Check(f"Nothing was sent: the text was written in the chat “{self.draft[0][:60]}”, but “{title[:60]}” is open now. Go back to that chat and send it there. Only if they mean what is in the open chat, send chat {json.dumps(title, ensure_ascii=False)} and then this step again, all in one reply")
        return None
    def _chat_after(self, a, win, foc, chat):
        """Keeps track of the open chat after a step: anything that may have opened another one makes what Claude read worthless."""
        if not C.is_chat(win): return
        do, key, label = a["do"], S.order(a.get("key", "")), a.get("label") or ""; owner = C.box(foc["name"]) if foc else None
        looking = chat.search and owner is None or bool(foc and owner is None and foc["kind"] != "document" and C.SEARCH.search(foc["name"]))
        if do == "type":
            if not looking: title = owner or (chat.title if chat.hwnd == win["hwnd"] else ""); self.draft = (title, time.monotonic()) if title else None
            return
        if do == "key" and key in C.ENTER or do == "click" and C.SEND.match(label):
            if looking: chat.title, chat.search = "", False
            else: self.draft = None
            return
        if do == "scroll" or do == "key" and key in C.EDITING: return
        if do == "key" and key in C.FINDING: chat.title, chat.search = "", True; return
        if do == "key" and chat.search and key in ("down", "up"): return
        if do in ("click", "double") and C.box(label) is not None: chat.search = False; return
        chat.title, chat.search = "", do in ("click", "double") and bool(C.SEARCH.search(label))

    def _act(self, t, a, front, i):
        """One physical action. Returns a problem for the model, or None."""
        do = a["do"]; question = None
        for attempt in range(2):
            with self.hands.lock:
                self.hands.wait_for_user(t.stop, mouse=do not in ("key", "type", "open", "switch"))
                if do in ("open", "switch"): self.ui("acting", task=t.id, text=S.describe(a), kind=do)
                if do == "open":
                    w = a["what"].strip()
                    hit = self._place(w)
                    if not hit: return f"There is no app called {w!r}"
                    risky = f"Open {hit[1]}" if re.search(r"uninstall|reset|format", hit[1], re.I) and hit[0] == "app" else None
                    if risky and question != risky: question = risky
                    else:
                        before = D.foreground()["hwnd"]
                        if D.launch(hit): t.hwnd = D.foreground()["hwnd"]; t.stop.wait(0.1); return None      # it was already open
                        end = time.monotonic() + 4
                        while D.foreground()["hwnd"] in (before, 0) and time.monotonic() < end:
                            if t.stop.wait(0.05): raise D.Stopped
                        f = D.foreground()
                        if f["pid"] != D.ME: t.hwnd = f["hwnd"]
                        t.still.wait(t.stop, 1.0, 0.5, 0.15); return None
                else:
                    if do == "switch":
                        if not 0 < a["w"] <= len(t.wins): return f"There is no window W{a['w']}"
                        w = t.wins[a["w"] - 1]; a["label"] = w["title"]
                        if not D.focus(w["hwnd"]): return "That window did not come to the front; try open"
                        t.hwnd = w["hwnd"]; t.stop.wait(0.1); return None
                    if i == 0 or attempt:
                        if t.hwnd and D.alive(t.hwnd) and not D.focus(t.hwnd): return "The window could not be brought to the front"
                    win = D.foreground()
                    if i == 0 and win["hwnd"] != front["hwnd"]: return "The screen changed before I acted; look again"
                    if i and not attempt and win["hwnd"] != t.hwnd: return "Another window came to the front; look again"
                    if win["pid"] == D.ME: return "My own window is in front; click the app you need"
                    under = D.at_point(a["x"], a["y"]) if "x" in a and do != "draw" else None
                    foc = D.focused() if do in ("type", "key") or do == "click" and C.SEND.match(a.get("label") or "") and C.is_chat(win) else None
                    ours = "x" in a and (D.is_ours(a["x"], a["y"]) or do == "drag" and D.is_ours(a["x2"], a["y2"]) or do == "draw" and any(D.is_ours(*p) for p in a["points"][::max(1, len(a["points"]) // 8)]))
                    if ours:
                        self.ui("dodge", y=a["y"]); end = time.monotonic() + 0.6
                        while ours and time.monotonic() < end:
                            t.stop.wait(0.04); ours = "x" in a and (D.is_ours(a["x"], a["y"]) or do == "drag" and D.is_ours(a["x2"], a["y2"]) or do == "draw" and any(D.is_ours(*p) for p in a["points"][::max(1, len(a["points"]) // 8)]))
                        under = D.at_point(a["x"], a["y"]) if "x" in a and do != "draw" else None
                    if "el" in a and not ours and D.window_at(a["x"], a["y"])["pid"] != win["pid"]:
                        return f"Another window is covering “{a['label'][:40]}”. " + ("It may already have the cursor in it: if so just type. Otherwise " if a["el"]["kind"] in ("field", "document") else "") + "Move or minimize the other window, or use the visible part by pixel"
                    if p := self._right_chat(a, win, foc, t.said, t.chat): return p
                    a["term"] = t.term
                    if do in ("click", "double", "right"): t.term = bool(S.TERMINAL.search(a.get("label") or "") or under and S.TERMINAL.search(under["name"]))
                    row = " ".join(a.get("row") or [a["key"]]) if do == "key" else ""
                    risk = S.check(a, win, under, foc, ours, t.said, next((e["name"] for e in t.els if row and e.get("keys") == row), ""))
                    if risk and question != risk: question = risk
                    else:
                        self.ui("acting", task=t.id, text=S.describe(a), kind=do)
                        if do == "click" and win["exe"] == "mspaint.exe" and S.TOOL.search(a.get("label") or ""): self.tool = a["label"]
                        if do == "click": self.hands.click(a["x"], a["y"], t.stop)
                        elif do == "double": self.hands.click(a["x"], a["y"], t.stop, times=2)
                        elif do == "right": self.hands.click(a["x"], a["y"], t.stop, "right")
                        elif do == "drag": self.hands.drag(a["x"], a["y"], a["x2"], a["y2"], t.stop)
                        elif do == "draw": self.hands.stroke(a["points"], t.stop)
                        elif do == "scroll": self.hands.scroll(a["dir"], a["n"])
                        elif do == "key": self.hands.press(a["key"])
                        elif do == "type": self.hands.type(a["text"], t.stop)
                        self._chat_after(a, win, foc, t.chat)
                        shell = do == "key" and "win" in S.order(a["key"]).split("+") and S.order(a["key"]) not in ("win+r", "win+x")      # Windows' own keys bring up something new on purpose; the two that start commands get looked at first
                        time.sleep(0.01 if do == "draw" else 0.35 if shell else 0.05); f = D.foreground()
                        if f["hwnd"] and f["pid"] != D.ME: t.hwnd = f["hwnd"]
                        if f["pid"] != win["pid"] and not shell: return f"Did: {S.describe(a)}. That brought another window to the front ({f['title'][:50]!r}), so any steps after it were not run; look again"
                        return None
            # asked with the hands free, so the other task can carry on; everything is checked again afterwards
            if attempt or self.ask(t, question + "?", "yesno") is not True: return f"The user did not approve: {question}. Do not try to get around it."
        return "The screen changed while waiting for approval; look again"
