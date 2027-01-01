"""Settings, kept in settings.json next to the app."""
import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "settings.json"
DEFAULTS = {
    "name": "Claude",
    "name_aliases": ["claude", "claud", "cloud", "clod", "claude's", "clawed", "clyde", "klaud", "claudia", "glide", "גלייד", "קלוד", "קלאוד", "כלוד"],
    "listen_mode": "all",           # all: everything said is for it, no filter | smart: works out when you mean it | name: only after its name
    "language": "auto",             # auto: works out for every sentence whether it is English or Hebrew | en | he: always that one, nothing to guess
    "auto": True,                   # True = acts by itself and asks only before risky things | False = asks before every step
    "model": "claude-sonnet-5-6",   # does the ordinary commands. On drawn screens as quick as claude-haiku-5-5 or quicker and much better at hard ones, but list price 20 times as much
    "judge_model": "claude-haiku-5-5",      # only for listen_mode smart: was that meant for Claude?
    "effort": "low",
    "strong_model": "claude-opus-5-6",      # takes over when a job is hard, long or stuck; "" = never. A hard job costs about 35% more than with claude-sonnet-5-6 and is done sooner. List price twice Sonnet's
    "strong_effort": "medium",
    "daily_token_limit": 0,         # 0 = none; the real limits of the Claude plan are what counts
    "use_extra_credits": False,     # False = stop when the plan is used up instead of spending paid credits
    "log": True,                    # glide.log: what was heard and done; older ones and tasks.jsonl are kept in logs/ for log_days
    "log_days": 30,
    "dictation_pause": 3.0,         # seconds of quiet before a text you are dictating counts as finished; "send it" or "that's it" ends it at once
    "shared": False,                # others see Glide when the whole screen is shared (Discord and so on)
    "phone": False,                 # the Glide app on a phone may connect (remote.py); switched on by "Phone" in the icon's panel
    "phone_port": 47800,
    "debug": False,                 # a panel with everything it hears and does (trace.py)
    "max_steps": 400,             # only a last safety net: a task ends when it is finished or stops getting anywhere (job.py)
    "mic": None,
    "cuda_dirs": [],                # folders with the CUDA 12 libraries (cublas64_12.dll and so on), if Windows does not find them by itself
    "live_model": "Systran/faster-whisper-small",
    "hebrew_model": "ivrit-ai/whisper-large-v3-turbo-ct2",
    "custom_instructions": "",
    "voice_shortcuts": [],          # one sentence that does several things (shortcuts.py). None are built in
}

BY_HAND = ("voice_shortcuts",)      # Glide never changes these, so what the file says now always counts, also while it runs

def read():
    """What the file says. ValueError when it is not valid JSON."""
    d = json.loads(FILE.read_text("utf-8-sig"))
    if not isinstance(d, dict): raise ValueError("it must begin with { and end with }")
    return d
def changed():
    """A number that is different after every change of the file."""
    try: return FILE.stat().st_mtime_ns
    except OSError: return 0

def load():
    d = dict(DEFAULTS)
    try:
        d.update(read())
    except FileNotFoundError:
        pass
    except ValueError as e:
        print("settings.json is not valid JSON, using defaults:", e)
    return d

def save(d):
    try: now = read(); d = {k: v for k, v in d.items() if k not in BY_HAND} | {k: now[k] for k in BY_HAND if k in now}
    except FileNotFoundError: pass
    except ValueError: os.replace(FILE, FILE.with_suffix(".broken.json"))       # a slip while editing by hand: keep their work
    d = {k: v for k, v in d.items() if v != DEFAULTS.get(k)}     # only what was changed, so better defaults still arrive
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, FILE)
