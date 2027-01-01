"""What was said: is it for us, and can part of it start before the sentence ends?
Pure functions, no I/O."""
import re, unicodedata
from difflib import SequenceMatcher

HEB = re.compile(r"[\u0590-\u05ff]")
OPEN = r"(?:open(?: up)?|launch|start|תפתחי|תפתח|פתחי|פתח|לפתוח)"
POLITE = r"(?:(?:please|can you|could you|now|ok|okay|אתה יכול|את יכולה|תוכל|בבקשה|עכשיו)\s+)*"
SITES = {"youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "google": "https://www.google.com",
         "netflix": "https://www.netflix.com", "chatgpt": "https://chatgpt.com", "github": "https://github.com",
         "wikipedia": "https://www.wikipedia.org", "reddit": "https://www.reddit.com"}
ALIASES = {"chrome": "google chrome", "כרום": "google chrome", "ספוטיפיי": "spotify", "ספוטיפי": "spotify", "ספוטיפיה": "spotify",
           "דיסקורד": "discord", "וואטסאפ": "whatsapp", "ווטסאפ": "whatsapp", "ואטסאפ": "whatsapp", "מחשבון": "calculator",
           "פנקס רשימות": "notepad", "הגדרות": "settings", "יוטיוב": "youtube", "ג'ימייל": "gmail", "גימייל": "gmail",
           "גוגל": "google", "סטים": "steam", "cloud": "claude", "קלוד": "claude", "קלאוד": "claude", "פיינט": "paint", "פינט": "paint", "צייר": "paint", "סטרימיו": "stremio", "דפדפן": "google chrome", "סייר הקבצים": "file explorer", "קבצים": "file explorer", "edge": "microsoft edge", "explorer": "file explorer", "files": "file explorer",
           "roblox": "roblox player", "רובלוקס": "roblox player", "בלנדר": "blender"}
STOPS = {"stop", "stop it", "stop that", "cancel", "cancel that", "never mind", "nevermind", "עצור", "עצרי", "תעצור", "תעצרי", "תפסיק", "תפסיקי", "הפסק", "די", "בטל", "תבטל", "סטופ"}
YES = {"yes", "yeah", "yep", "sure", "do it", "go ahead", "approve", "yes please", "כן", "תאשר", "מאשר", "מאשרת", "קדימה", "בטח"}
NO = {"no", "nope", "dont", "do not", "לא", "אל תעשה", "אל תעשי"} | STOPS
NEW = re.compile(r"^(?:also|meanwhile|at the same time|in the meantime|new task|במקביל|בינתיים|משימה חדשה)\b[\s,:]*", re.I)
NEVER_EARLY = re.compile(r"uninstall|remove|reset|cheat|regedit|registry|powershell|command prompt|terminal|cmd|format", re.I)

def norm(s):
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[\u0591-\u05c7]", "", s).replace("’", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", s)).strip()

def plain(s):
    return norm(s).replace("'", "")

def is_stop(s): return plain(s) in STOPS
_halt = re.compile(r"(?<!don't )(?<!dont )(?<!אל )(?<!לא )\b(?:stop|cancel|תעצור|עצור|תעצרי|עצרי|תפסיק|תפסיקי|הפסק|תבטל)(?:\s+(?:it|that|now|everything|doing|this|please|what|you're|you|are|right|all|רגע|עכשיו|הכל|את|זה|כל|מה|שאתה|עושה|לעשות|לצייר|בבקשה|כבר|טוב|קלוד|claude))*$", re.I)
def wants_stop(s):
    """Said while it is busy: 'ok wait, Claude, stop everything you are doing'."""
    return is_stop(s) or bool(_halt.search(norm(s)))

_self = r"(?:yourself|your self|glide|the assistant|את עצמך|עצמך|את גלייד|גלייד)"
_not = r"(?<!don't )(?<!dont )(?<!never )(?<!אל )(?<!לא )"
_quit = re.compile(rf"{_not}\b(?:close|quit|exit|shut|shut down|turn off|switch off|kill|terminate|turn|תסגור|תסגרי|סגור|סגרי|תכבה|תכבי|כבה|כבי|לסגור|לכבות)\s+(?:down\s+)?{_self}(?:\s+(?:off|down))?\b")
_sleep = re.compile(rf"{_not}\b(?:stop listening|quit listening|don't listen|dont listen|go to sleep|go sleep|take a (?:break|nap)|mute yourself|pause yourself|be quiet|(?:תפסיק|תפסיקי|הפסק|להפסיק) להקשיב|אל תקשיב|אל תקשיבי|(?:לך|לכי|תלך|תלכי) לישון|תישן|תשני|תשתיק את עצמך|תשתיקי את עצמך|(?:קח|קחי|תיקח) הפסקה)\b")
_halt_self = re.compile(rf"{_not}\b(?:stop|pause|תעצור|תעצרי|עצור|תפסיק|תפסיקי)\s+{_self}\b")
_wake = re.compile(r"\b(?:wake up|start listening|listen again|come back|are you there|תתעורר|תתעוררי|תקום|קום|תחזור|תחזרי|תקשיב|תקשיבי|אתה שם|בוקר טוב)\b")
_later = re.compile(r"\b(?:when|after|once|until|if|then|כשאתה|כשתסיים|אחרי|ברגע|ואז|אם|עד)\b")
def self_order(s):
    """What was asked of the assistant itself: 'quit', 'sleep', 'stop' or None. Things for later ('when you finish...') are left to Haiku."""
    t = norm(s)
    if len(t.split()) > 9 or _later.search(t): return None
    return "quit" if _quit.search(t) else "sleep" if _sleep.search(t) else "stop" if _halt_self.search(t) else None
def about_self(s):
    """Did they say anything about the assistant going away? Haiku may only close or silence it if so."""
    t = norm(s); return bool(_quit.search(t) or _sleep.search(t) or re.search(_self + r"|\b(?:bye|goodbye|good night|ביי|להתראות|לילה טוב)\b", t))
_debug = re.compile(r"\b(?:debug(?:ging)? mode|(?:מצב|במצב) (?:debug|דיבאג|דיבג|דיבגינג|דיבאגינג))\b")
_away = re.compile(r"\b(?:off|close|hide|exit|stop|disable|out|תסגור|תסגרי|סגור|תכבה|תכבי|כבה|תצא|צא|תסתיר|תוריד|תפסיק|תבטל)\b")
def debug_order(s):
    """'debug mode on' -> True, 'תסגור את מצב דיבאג' -> False, anything else None."""
    t = norm(s); return None if not _debug.search(t) or len(t.split()) > 8 or re.search(r"\b(?:why|how|what|למה|איך|מה)\b", t) else not _away.search(t)
_share = re.compile(r"\b(?:screen ?shar(?:e|ing)|(?:ב|מ|ל)?(?:ה)?שיתוף (?:ה)?מסך)\b")
_mine = re.compile(r"\b(?:yourself|glide|claude|your (?:icon|window|app)|you|(?:את )?עצמך|אותך|גלייד|קלוד|האפליקציה שלך|האייקון שלך)\b")
_unshow = re.compile(r"\b(?:don'?t|dont|not|no|אל|לא|בלי|תעלים|תעלימי|תיעלם)\b")
def share_order(s):
    """'show yourself in screen share' -> True, 'תסתיר את עצמך בשיתוף מסך' -> False, anything else None."""
    t = norm(s)
    if not _share.search(t) or not _mine.search(t) or not re.search(r"\b(?:show|hide|appear|visible|see|be|let|תראה|תראי|תופיע|תופיעי|תסתיר|תסתירי|שיראו|יראו|רואים|תציג|תעלים|תיעלם)\b", t) or len(t.split()) > 11 or re.search(r"\b(?:why|how|what|למה|איך|מה)\b", t): return None
    return not (_away.search(t) or _unshow.search(t))
_phone = re.compile(r"(?:please )?(?:connect|pair|link|add) (?:to )?(?:my|the|a) phone(?: to (?:you|yourself|glide|claude))?|(?:תתחבר|תתחברי|ת?חבר|ת?חברי) (?:אליך )?(?:ל|את ה)(?:טלפון|פלאפון|נייד)(?: שלי)?(?: אליך| לגלייד| לקלוד)?")
def phone_order(s):
    """'connect my phone': shows the code for the Glide app. 'connect my phone to the speaker' is an ordinary job."""
    return bool(_phone.fullmatch(norm(s)))
# The sentences about Glide itself, in the order they count: (name, finds its value or None). A new one needs a line here and one in Agent._obey; everything else asks this table.
ORDERS = (("self", self_order), ("debug", debug_order), ("share", share_order), ("phone", lambda s: phone_order(s) or None))
def orders(s):
    """(name, value) for every one of ORDERS that this sentence is."""
    return ((n, v) for n, find in ORDERS if (v := find(s)) is not None)
def wakes(s): return bool(_wake.search(norm(s)))
_goon = re.compile(r"\b(?:continue|carry on|go on|keep (?:going|trying|at it|doing|working)|don'?t (?:stop|give up)|do not (?:stop|give up)|until (?:you|it|its|it's|the|all|every)|finish it|ו?ת?משי(?:ך|כי)|להמשיך|אל ת(?:פסיק|פסיקי|עצור|עצרי|וותר|וותרי)|בלי לעצור|עד ש\w*|עד הסוף|תסיים|תסיימי)\b")
def goes_on(s):
    """'just continue', 'don't stop until level 25', 'תמשיך': they want the job done to its end."""
    return bool(_goon.search(norm(s).replace("’", "'")))
_handed = re.compile(r"\b(?:tell me (?:to|how|which|what|if|when|whether)|let me know|say (?:the word|if|which|when|continue)|if you(?:'d| would)? (?:like|want|say|prefer|tell)|do you want|would you like|want me to|shall i|should i|i'?ll (?:keep going|continue|carry on)|i can (?:keep|continue|carry on|try)|still not (?:finished|done)|not (?:finished|done) yet|still (?:stuck|failing|working)|(?:i'?m|i am|got|am) stuck|i'?d need|ran out|"
    r"(?:ת?גיד|ת?גידי|אמור|אמרי) לי|רוצה ש|תרצה ש|האם להמשיך|להמשיך|אמשיך|נתקעתי|עדיין לא (?:סיימתי|גמרתי|הצלחתי)|לא סיימתי)\b")
def hands_back(s):
    """An answer that gives an unfinished job back to the user: 'Still not finished. Tell me to keep going and I will'."""
    return bool(_handed.search(norm(s).replace("’", "'")))
def is_yes(s): return plain(s) in YES
def is_no(s): return plain(s) in NO

LEAD = {"hey", "hi", "hello", "ok", "okay", "yo", "so", "um", "uh", "er", "hmm", "well", "now", "and", "please", "alright", "right", "there", "look", "listen", "היי", "הי", "הלו", "שלום", "אוקיי", "אוקי", "אה", "אז", "טוב", "אמ", "נו", "תשמע", "תשמעי", "סליחה", "בבקשה", "יאללה", "עכשיו"}
_heb_name = re.compile(r"[קכ]לא?ו{1,2}[דטןב]ס?")       # the ways Hebrew speech recognition spells Claude
def _is_name(w, al): return norm(w) in al or bool(_heb_name.fullmatch(norm(w)))
def strip_name(text, aliases):
    """The command when the name is said to call it: first ("um, hey Claude, ...") or last after a comma ("..., Claude"). Else None."""
    words = text.split(); al = {norm(a) for a in aliases}
    for i, w in enumerate(words[:4]):
        if _is_name(w, al): return " ".join(words[i + 1:]).lstrip(" ,.:-!?")
        if norm(w) not in LEAD: break
    if len(words) > 1 and _is_name(words[-1], al) and words[-2].endswith((",", ".", "!", "?")): return " ".join(words[:-1]).rstrip(" ,")
    return None

_verb = re.compile(r"^(?:please )?(?:(?:can|could) you )?(?:open|close|click|press|type|write|search|find|play|pause|stop|scroll|go|switch|turn|set|make|mute|unmute|delete|remove|copy|paste|save|send|undo|start|join|leave|show me|add|change|put|move|"
    r"ו?[תה]?י?(?:פתח|סגור|לחץ|רשום|כתוב|קליד|הקלד|חפש|נגן|עצור|גלול|כנס|חזור|עבור|מחק|שמור|שלח|וריד|הורד|גביר|הגבר|נמיך|הנמך|פעיל|הפעל|כבה|זיז|שנה|חליף|עתיק|העתק|דביק|הדבק|בטל|סמן|בחר|תקן|וסיף|הוסף|צייר|גדיל|קטין|שתיק|השתק|צטרף|הצטרף|חליק|נתק)י?|ו?ת?(?:שים|שימי|שמי)|ו?ת(?:עשה|עשי|צא|צאי|פסיק|פסיקי|תחיל|תחילי)|צא|צאי)\b(?! (?:לי )?לב\b)|^ו?ת(?:גיד|ענה)י? ל", re.I)
_soft = LEAD | {"no", "not", "that", "like", "just", "but", "לא", "כאילו", "רק", "פשוט", "רגע", "שנייה", "אבל", "גם", "אחי", "אוי", "מה", "כן"}
def asks(text):
    """Does it begin like something to do: 'no, make it full screen', 'כאילו תחזור לרובלוקס'?"""
    w = norm(text).split()
    while w and w[0] in _soft: w.pop(0)
    return bool(_verb.match(" ".join(w)))

_about = {"with", "to", "about", "the", "of", "using", "use", "asked", "told", "ask", "tell", "and", "or", "is", "not", "עם", "של", "את", "על", "לו", "לה", "או", "זה", "כמו", "בלי"}
def called(text, aliases):
    """The part that is for the assistant when its name calls it anywhere: 'wow, look at that! Claude, close it' -> 'close it'. None when it was not called ('it works with Claude').
    '' means that only the name was for it so far."""
    words = text.split(); al = {norm(a) for a in aliases}; name = [_is_name(w, al) for w in words]
    for i, w in enumerate(words):
        if not name[i] or i and name[i - 1]: continue
        j = i + 1
        while j < len(words) and name[j]: j += 1
        first = all(norm(x) in LEAD for x in words[:i]); pause = i and words[i - 1][-1] in ",.!?;:…-"
        before, rest = " ".join(words[:i]), " ".join(words[j:]).lstrip(" ,.:-!?")
        if rest:
            if first: return rest
            if pause or norm(words[i - 1]) not in _about and asks(rest): return before + " " + rest if asks(before) or is_text(before) else rest
        elif first: return ""
        elif pause or norm(words[i - 1]) not in _about and asks(before):
            if words[i - 1][-1] == "," or asks(before): return before.rstrip(" ,")
            last = re.split(r"(?<=[.!?…])\s+", before)[-1]; return last if asks(last) else ""
    return None

_dangling = re.compile(r"(?:^|\s)(?:and|then|the|a|an|to|of|in|on|with|for|can|can you|could you|please|my|this|that is|i want|i want you to|open|click|type|write|search|let's|um|uh|so|but|or|את|ו|של|על|עם|תפתח|תלחץ|תכתוב|אתה יכול|את יכולה|תוכל|תוכלי|אפשר|אני רוצה|אני רוצה ש|תעשה|תשים|תחפש|תזיז|תגרור|אז|גם|או|עד|אל|לתוך|בבקשה)[\s,.?…-]*$", re.I)
def unfinished(text, aliases):
    """They paused, but this cannot be the whole sentence: only the name, or ending in 'can you', 'and the' ..."""
    cmd = strip_name(text, aliases)
    al = {norm(a) for a in aliases}; w = text.split()
    return cmd == "" or bool(w) and _is_name(w[-1], al) or bool(_dangling.search(text)) or text.rstrip().endswith((",", "..."))

_write = re.compile(r"(?:^|[,.;!?]\s*|\b(?:and|then|to|please|now|you|just|ok|okay|glide|claude)\s+)(?P<en>write|type|dictate|jot down|note down|add the (?:words?|text)|tell (?!me\b|us\b)\w|say to \w|(?:reply|answer|respond)(?: \w+)? (?:that|with|saying)\b|(?:send|text|message) (?:\w+ ){1,4}?(?:that|saying)\b)"
    r"|(?<!מה)(?<!מי)(?<!איך)(?<!איפה)(?<!זה)(?:^|\s)(?P<he>ו?(?:ת|ל)(?:רשום|רשמי|כתוב|כתבי|קליד|קלידי|הקליד|כתיב|כתיבי|וסיף את המי)|(?:רשום|רשמי|כתוב|כתבי|הקלד|הקלידי) (?:ל|את|ש|לו|לה|פה|כאן|שם)|ו?ת(?:גיד|גידי|ענה|עני) ל(?!י(?:\s|$)|נו(?:\s|$)|קלוד)|ו?ת(?:שלח|שלחי) (?:ל\S+\s+)(?:\S+\s+)?(?:הודעה\s+)?ש)", re.I)
def dictation(text):
    """Where the words to write down begin ('open WhatsApp and | write to Asaf that ...'), or None when nothing is being dictated."""
    m = _write.search(text); return None if not m else m.start("en") if m["en"] else m.start("he")
_edit = re.compile(r"^(?:(?:no|now|please|ok|okay|and|לא|עכשיו|אוקיי|טוב) )*(?:delete|remove|erase|change|replace|fix|undo|open|close|make|go|click|press|scroll|switch|select|copy|search|start|stop|ו?ת(?:מחק|מחקי|שנה|שני|חליף|חליפי|תקן|תקני|פתח|פתחי|סגור|סגרי|לחץ|לחצי|עבור|עברי|בטל|בטלי|סמן|סמני|עתיק|עתיקי|חפש|חפשי|וריד|ורידי|עצור|עצרי|פסיק|פסיקי|עשה|עשי))\b")
def is_text(text):
    """The whole sentence is something to write down, so no word in it is an order ('write: close yourself')."""
    return dictation(text) == 0
def new_request(text):
    """Right after a dictation: is this something to do, rather than more of the text?"""
    return bool(_edit.search(norm(text)))
_end = re.compile(r"(?:^|[\s,.])(?:(?:and |then )?(?:send(?: it| that| this)?|press enter|hit enter)|that'?s it|that'?s all|that is all|i'?m done|end of (?:text|message)|ו?ת?(?:שלח|שלחי)(?: (?:לו|לה|להם|את זה|את ההודעה))?|זהו(?: זה)?|זה הכל|סיימתי|סוף(?: הודעה| ציטוט)?|ו?ת?(?:לחץ|לחצי) (?:על )?אנטר)(?: (?:please|now|claude|בבקשה|עכשיו|קלוד))*[\s.!,]*$", re.I)
def dictated(text):
    """They said that the text is over: '..., send it', '... זהו'."""
    return bool(_end.search(text))

def stable_prefix(a, b):
    """Words that two consecutive live transcripts agree on."""
    out = []
    for x, y in zip(a.split(), b.split()):
        if norm(x) != norm(y): break
        out.append(y)
    return " ".join(out)

class Apps:
    def __init__(self, items, running=lambda name: False):      # items: [(name, app id)]
        self.running = running
        self.by = {}
        for n, i in sorted(items, key=lambda x: len(x[0])):
            self.by.setdefault(norm(n), (n, i))

    def find(self, spoken, cutoff=0.7):
        """('app', name, id) | ('site', name, url) | None"""
        q = re.sub(r"^(?:the|my|a|את ה|את)\s+", "", norm(spoken))
        q = re.sub(r"^(?:אפליקציה|אפליקציית|תוכנה|תוכנת)\s+(?:של\s+)?", "", q)
        q = re.sub(r"(?:\s+(?:app|application|program|website|window|please|for me|now|בבקשה|רגע|עכשיו|שנייה))+$", "", q)
        q = ALIASES.get(q, q)
        if HEB.search(q) and len(q) > 3:        # דיסקורט is דיסקורד
            near = max(ALIASES, key=lambda k: SequenceMatcher(None, q, k).ratio())
            if SequenceMatcher(None, q, near).ratio() >= 0.8: q = ALIASES[near]
        if len(q) < 2: return None
        if q in self.by: return ("app", *self.by[q])
        if q in SITES: return ("site", q, SITES[q])
        if len(q) >= 4 and (more := [k for k in self.by if k.startswith(q + " ") and not NEVER_EARLY.search(k)]): return ("app", *self.by[min(more, key=len)])        # "OBS" is "OBS Studio"
        best, score = None, 0
        for k in self.by:
            r = SequenceMatcher(None, q, k).ratio()
            if r > score: best, score = k, r
        # longer than 4 letters only: "note" must not become some other app
        return ("app", *self.by[best]) if best and score >= cutoff and len(q) > 4 else None

_open = re.compile(rf"^{POLITE}{OPEN}\s+(?P<what>.+)$", re.I)
_cut = re.compile(r"[,.;!?]|\s(?:and|then|to|actually|so|אבל|ואז|ותחפש|ותנגן|ואחרי)\b|\sו(?=[\u05d0-\u05ea]{3,})", re.I)

def open_target(text):
    """'open Spotify and play' -> ('Spotify', 'and play'); None if it is not an open command."""
    m = _open.match(text.strip())
    if not m: return None
    what = m["what"]
    c = _cut.search(what)
    return (what[:c.start()].strip(), what[c.start():].strip(" .,!?")) if c else (what.strip(), "")

def early_open(stable, apps):
    """App to open mid-sentence. Needs something after the name, so 'open note...' is not cut short."""
    t = open_target(stable)
    if not t or not t[1] and not re.search(r"[,.;!?]$", stable): return None
    hit = apps.find(t[0])
    return None if not hit or NEVER_EARLY.search(hit[1]) else hit

_go = re.compile(rf"^{POLITE}(?:(?:go|switch|get|take me|move)(?: back| over)? to|bring up|(?:תעבור|תעברי|עבור|תחזור|תחזרי|חזור|תלך|תלכי|לך|תיכנס|תיכנסי|תכנס|כנס|היכנס)(?: חזרה| בחזרה)?(?= ל))\s+(?P<what>.+)$", re.I)
def switch_target(text, apps):
    """'go back to Discord' -> that app, if it is open right now. 'go to settings' stays a question for Haiku."""
    m = _go.match(text.strip().rstrip(".!?")); w = m and m["what"]
    if not m or _cut.search(w): return None
    hit = apps.find(re.sub(r"^ל", "", w) if HEB.match(w) else w)
    return hit if hit and hit[0] == "app" and not NEVER_EARLY.search(hit[1]) and apps.running(hit[1]) else None

def instant(text, apps):
    """Whole commands that need no AI."""
    t = norm(text)
    m = re.fullmatch(r"(?:please )?(?:scroll|תגלול|תגללי|גלול) (up|down|למעלה|למטה)(?: (?:a bit|a little|קצת))?", t)
    if m: return ("scroll", "up" if m[1] in ("up", "למעלה") else "down")
    if hit := switch_target(text, apps): return ("open", hit)
    o = open_target(text)
    if o and not o[1]:
        hit = apps.find(o[0])
        if hit and not NEVER_EARLY.search(hit[1]): return ("open", hit)
    return None

_click = re.compile(r"^(?:please |can you |could you |בבקשה )*(?:click|press|hit|tap|תלחץ|תלחצי|לחץ|לחצי)(?: on| the| על| את)* (.+?)(?: button| link| tab| icon| please| up there| down there| there| בבקשה)*$")
def click_target(text):
    """'click on the Save button' -> 'save'. Only a whole sentence that is nothing else."""
    m = _click.match(norm(text)); w = re.sub(r"^(?:כפתור |הכפתור |ה ?(?=[a-z]))", "", m[1]) if m else ""
    return w if w and len(w.split()) < 6 and not re.search(r"\b(?:and|then|ואז|first|second|last|next|other|double|right)\b", w) else None

_press = re.compile(r"^(?:please )?(?:press|hit|push|תלחץ|תלחצי|לחץ|לחצי|תעשה|תעשי)(?: on| the| על| את)* (.+?)(?: key| button| please| בבקשה| עכשיו| now)*$")
SPOKEN = {"control": "ctrl", "ctrl": "ctrl", "קונטרול": "ctrl", "קונטרל": "ctrl", "alt": "alt", "אלט": "alt", "shift": "shift", "שיפט": "shift", "windows": "win", "win": "win",
          "enter": "enter", "return": "enter", "אנטר": "enter", "אינטר": "enter", "escape": "esc", "esc": "esc", "אסקייפ": "esc", "tab": "tab", "טאב": "tab", "space": "space", "spacebar": "space", "רווח": "space",
          "up": "up", "down": "down", "left": "left", "right": "right", "delete": "delete", "backspace": "backspace", **{f"f{i}": f"f{i}" for i in range(1, 13)}, **{c: c for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
ALONE = {"enter", "esc", "tab", "space", "backspace", *(f"f{i}" for i in range(1, 13))}        # 'press delete' or 'press x' may well mean a button
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe"}
SAY = {"enter": "enter", "אנטר": "enter", "undo": "ctrl+z", "redo": "ctrl+y", "copy": "ctrl+c", "תעתיק": "ctrl+c", "paste": "ctrl+v", "paste it": "ctrl+v", "תדביק": "ctrl+v", "תדביק את זה": "ctrl+v",
       "select all": "ctrl+a", "select everything": "ctrl+a", "תבחר הכל": "ctrl+a", "תסמן הכל": "ctrl+a", "save": "ctrl+s", "תשמור": "ctrl+s"}
SAY_WEB = {"new tab": "ctrl+t", "open a new tab": "ctrl+t", "טאב חדש": "ctrl+t", "תפתח טאב חדש": "ctrl+t", "close tab": "ctrl+w", "close the tab": "ctrl+w", "close this tab": "ctrl+w", "תסגור את הטאב": "ctrl+w",
           "next tab": "ctrl+tab", "הטאב הבא": "ctrl+tab", "refresh": "f5", "refresh the page": "f5", "תרענן": "f5", "תרענן את הדף": "f5", "go back": "alt+left", "תחזור אחורה": "alt+left", "go forward": "alt+right"}
def shortcut(text, exe=""):
    """A whole sentence that is just a key: 'press control S', 'תלחץ אנטר', 'copy'. Pressed at once, with no AI. Else None."""
    t = norm(text)
    if t in SAY: return SAY[t]
    if exe in BROWSERS and t in SAY_WEB: return SAY_WEB[t]
    m = _press.match(t); w = [SPOKEN.get(x) for x in m[1].replace(" plus ", " ").split()] if m else []
    if not w or None in w or len(w) > 4: return None
    if len(w) == 1: return w[0] if w[0] in ALONE else None
    return "+".join(w) if all(x in ("ctrl", "alt", "shift", "win") for x in w[:-1]) and w[-1] not in ("ctrl", "alt", "shift", "win") else None

_part = re.compile(r"[,.;!?]+(?=\s|$)|\s(?:and|then|ואז|ואחר כך)\s|\s(?=ו(?:ת|אז|ל)[\u05d0-\u05ea]{2,})", re.I)
def parts(text):
    """How many parts of an unfinished request are complete: 'click the bar and write' -> 1."""
    return len([m for m in _part.finditer(text) if text[:m.start()].strip()])

CHANGED = re.compile(r"\b(?:no|wait|actually|instead|not that|sorry|scratch that)\b|(?:^|\s)(?:לא|רגע|בעצם|סליחה|במקום)(?:\s|$|,)", re.I)
def changed_mind(before, after):
    a, b = norm(before).split(), norm(after).split(); i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]: i += 1
    return bool(CHANGED.search(" ".join(b[i:])))

_ask = re.compile(r"\b(open|close|click|press|tap|write|type|search|find|look|play|pause|skip|stop|scroll|go|turn|set|change|make|move|delete|copy|paste|save|send|message|tell|show|explain|read|check|fix|add|create|put|select|choose|pick|start|run|download|undo|what|what's|who|where|when|why|how|which|is|can|could|would|please|no|not|actually|now|next|back|again)\b"
    r"|(?:^|\s)(?:ו|ת|ש)*(?:פתח|סגור|לחץ|כתוב|הקלד|קליד|חפש|מצא|נגן|עצור|גלול|לך|שנה|תעשה|עשה|מחק|העתק|שמור|שלח|הראה|ראה|הסבר|סביר|קרא|בדוק|תקן|הוסף|שים|בחר|הפעל|פעיל|גביר|נמיך|עבור|חזור|מה|מי|איפה|מתי|למה|איך|איזה|האם|אפשר|בבקשה|לא|עכשיו)", re.I)
def could_be_request(text):
    """Cheap first look at the opening words, used only while there is a lot of talk that is not for us."""
    return bool(_ask.search(" ".join(text.split()[:8])))
