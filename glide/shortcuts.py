"""Saved voice shortcuts: one sentence that does several things. They are kept in settings.json under voice_shortcuts:
[{"name": what it is called, "say": [the sentences that start it], "steps": [{kind: value}, ...]}]
Only reads and matches them; agent.py runs them (_saved). A new kind of step needs a line in STEPS here and, if it is not one of Claude's own commands, one in Agent._step."""
import re
from . import desktop as D, intent as I

def _words(v):
    if not isinstance(v, str) or not v.strip(): raise ValueError("needs words")
    return v
def _key(v): D.keys(_words(v)); return "+".join(p.strip() for p in v.lower().split("+"))
def _secs(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v <= 60: raise ValueError("needs a number of seconds, 60 at most")
    return v
# kind: (reads the value or says what is wrong with it, the same step as one of Claude's commands (brain.py), an example)
STEPS = {"open":  (_words, lambda v: {"do": "open", "what": v.strip()}, '"Notepad"'),
         "press": (_key,   lambda v: {"do": "key", "key": v}, '"ctrl+n"'),
         "type":  (_words, lambda v: {"do": "type", "text": v}, '"Hello"'),
         "wait":  (_secs,  lambda v: {"do": "wait", "s": v}, "2"),
         "ask":   (_words, lambda v: {"do": "spawn", "text": v.strip()}, '"play some jazz"')}

_ends = re.compile(rf"^{I.POLITE}|(?:\s+(?:please|now|בבקשה|עכשיו))+$")
def key(s): return _ends.sub("", I.plain(s)).strip()
def taken(s): return I.wants_stop(s) or I.is_yes(s) or I.is_no(s) or I.wakes(s) or next(I.orders(s), None) is not None

def step(x):
    """{"press": "ctrl+n"} -> {"do": "key", "key": "ctrl+n"}"""
    if not isinstance(x, dict) or len(x) != 1: raise ValueError('it must look like {"open": "Notepad"}')
    (kind, v), = x.items()
    if kind not in STEPS: raise ValueError(f"there is no “{kind}”, only {', '.join(STEPS)}")
    read, act, example = STEPS[kind]
    try: return act(read(v))
    except ValueError as e: raise ValueError(f'{e}, like {{"{kind}": {example}}}')

class Shortcuts:
    def __init__(self, raw):
        self.by, self.problems = {}, []         # by: {sentence: shortcut}; problems: what is wrong in settings.json, in words. One bad shortcut does not take the others with it
        if not isinstance(raw, list): self.problems.append("voice_shortcuts must be a list"); raw = []
        for n, s in enumerate(raw, 1):
            try: s = self._read(s)
            except ValueError as e: self.problems.append(f"Voice shortcut {n}: {e}"); continue
            self.by.update((key(p), s) for p in s["say"])

    def _read(self, s):
        if not isinstance(s, dict): raise ValueError("it must look like {\"name\": ..., \"say\": [...], \"steps\": [...]}")
        name, say, steps = s.get("name"), s.get("say"), s.get("steps")
        if not isinstance(name, str) or not name.strip(): raise ValueError("it has no name")
        if not isinstance(say, list) or not say or not all(isinstance(p, str) and key(p) for p in say): raise ValueError(f"{name}: \"say\" must be a list of sentences")
        for p in say:
            if taken(p): raise ValueError(f"{name}: “{p}” already means something else to Glide")
            if key(p) in self.by: raise ValueError(f"{name}: “{p}” already starts {self.by[key(p)]['name']}")
        if not isinstance(steps, list) or not steps: raise ValueError(f"{name}: it has no steps")
        acts = []
        for n, x in enumerate(steps, 1):
            try: acts.append(step(x))
            except ValueError as e: raise ValueError(f"{name}, step {n}: {e}")
        if any(a["do"] == "spawn" for a in acts[:-1]): raise ValueError(f"{name}: “ask” can only be the last step")      # Claude takes its time; the next steps would get in its way
        return {"name": name.strip(), "say": say, "steps": acts}

    def find(self, text):
        """The shortcut this whole sentence starts, or None. The words must be the saved ones: a near miss goes to Claude."""
        return self.by.get(key(text))
    def begins(self, text):
        """Could this still become one of the sentences? Then nothing may start on half of it."""
        k = key(text); return bool(k) and any((p + " ").startswith(k + " ") for p in self.by)
    def complete(self, text):
        """It is one, and no longer one starts with the same words."""
        k = key(text); return k in self.by and not any(p.startswith(k + " ") for p in self.by)
