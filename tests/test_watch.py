"""The Apple Watch's way in. Only on 127.0.0.1; a pretend Glide, but its real questions and answers. No real mouse, screen or Claude."""
import json, socket, threading, time, types
import pytest
from glide import agent as A, desktop as D, watch as T
from test_remote import Agent, keys, home, wait     # noqa: F401
from test_dormant import door, quiet     # noqa: F401
from test_web import Phone, get, join
def post(port,m,secret="",host="pc.tail1234.ts.net",extra="",how="POST",raw=None):
    """(status, answer), as the Shortcuts app sends it through Tailscale."""
    b=raw if raw is not None else json.dumps(m).encode(); s=socket.create_connection(("127.0.0.1",port),5); s.settimeout(30); size="" if "ength" in extra or "ncoding" in extra else f"Content-Length: {len(b)}\r\n"
    s.sendall(f"{how} /watch HTTP/1.1\r\nHost: {host}\r\nGlide-Watch: {secret}\r\nContent-Type: application/json\r\n{size}{extra}\r\n".encode()+b); a=b""
    while x:=s.recv(65536): a+=x
    h,_,body=a.partition(b"\r\n\r\n"); return int(h.split()[1]),json.loads(body) if body else None
class Glide(Agent):
    """The pretend one, with the real way of asking."""
    ask,reply=A.Agent.ask,A.Agent.reply
    def command(s,t): s.did.append(("command",t)); s.then(t)
    def commands(s): return [x[1] for x in s.did if x[0]=="command"]
@pytest.fixture
def w(home,monkeypatch):
    monkeypatch.setattr(T,"WAIT",.6); monkeypatch.setattr(T,"QUIET",.3); a=home.agent; a.__class__=Glide; a.ask_lock=threading.Lock(); a.answered=threading.Event(); a.answer=None; a.then=lambda t: None; own=a.ui
    def ui(n,**k): own(n,**k); home.news(n,k)
    a.ui=ui; secret=home.keys.add_watch(); s=types.SimpleNamespace(home=home,a=a,secret=secret,send=lambda **m: post(home.web_port,m,secret)[1])
    def task(i=1):
        t=types.SimpleNamespace(id=i,stop=threading.Event()); a.tasks.append(t); return t
    s.task=task; yield s; [t.stop.set() for t in a.tasks]
def risky(w,said,text="Delete it?",kind="yesno",timeout=5,i=1):
    """A task that needs an answer. said: gets what it was told."""
    t=w.task(i)
    def go():
        try: said.append(w.a.ask(t,text,kind,timeout))
        except D.Stopped: return
        w.a.tasks.remove(t); w.a.ui("done",text="",task=t.id)
    threading.Thread(target=go,daemon=True).start()

def test_a_command_and_its_answer(w):
    def then(t): x=w.task(7); threading.Timer(.1,lambda: (w.a.tasks.remove(x),w.a.ui("answer",text="צהריים",task=7))).start()
    w.a.then=then; r=w.send(do="ask",text=" מה השעה ",once="1"); assert r["doing"]=="answer" and r["text"]=="צהריים" and w.a.commands()==["מה השעה"]
def test_a_long_one(w):
    w.a.then=lambda t: w.task(7); r=w.send(do="ask",text="book a flight",once="1"); assert r["doing"]=="busy" and "Still working" in r["text"]; w.a.ui("title",text="Flights",task=7); r=w.send(do="state",job=r["job"]); assert r["doing"]=="busy" and "Flights" in r["text"]
    w.a.ui("answer",text="of another task",task=8); assert w.send(do="state",job=r["job"])["doing"]=="busy"; w.a.tasks.clear(); w.a.ui("say",text="Booked",task=7); w.a.ui("done",text="",task=7); r=w.send(do="state",job=r["job"]); assert (r["doing"],r["text"])==("done","Booked") and w.send(do="state")["text"]=="Booked"
def test_quick_ones_and_mistakes(w):
    assert w.send(do="ask",text="scroll down",once="1")["doing"]=="done"           # nothing tells when it is over
    w.a.then=lambda t: w.a.ui("error",text="Discord did not open"); assert w.send(do="ask",text="open Discord",once="2")["doing"]=="error"
    def bad(t): raise RuntimeError("no")
    w.a.then=bad; r=w.send(do="ask",text="x",once="3"); assert r["doing"]=="error" and "glide.log" in r["text"]
    assert w.send(do="ask",text="  ",once="4")["doing"]=="error" and len(w.a.commands())==3
    w.a.gone=True; assert w.send(do="ask",text="y",once="5")["doing"]=="error" and len(w.a.commands())==3
def test_the_same_request_is_done_once(w):
    w.a.then=lambda t: w.task(); got=[]; ts=[threading.Thread(target=lambda: got.append(w.send(do="ask",text="send it",once="same"))) for _ in range(3)]; [t.start() for t in ts]; [t.join() for t in ts]
    assert len(got)==3 and len({r["job"] for r in got})==1 and w.a.commands()==["send it"]
    w.home.wrist.jobs.clear(); assert w.send(do="ask",text="send it",once="same")["doing"]=="late" and len(w.a.commands())==1
@pytest.mark.parametrize("word,value",[("yes",True),("no",False)])
def test_yes_and_no(w,word,value):
    said=[]; w.a.then=lambda t: risky(w,said); r=w.send(do="ask",text="delete the file",once="1"); assert r["doing"]=="ask" and r["kind"]=="yesno" and r["text"]=="Delete it?" and not said
    r=w.send(do="answer",question=r["question"],answer=word); assert r["doing"]=="done" and said==[value]
def test_words_as_an_answer(w):
    said=[]; w.a.then=lambda t: risky(w,said,"Which one?","text"); r=w.send(do="ask",text="call Dan",once="1"); assert r["kind"]=="text"; w.send(do="answer",question=r["question"],answer="the first"); assert said==["the first"]
def test_a_late_yes_approves_nothing(w):
    said=[]; w.a.then=lambda t: risky(w,said,"Delete one?",timeout=.3); old=w.send(do="ask",text="a",once="1")["question"]; assert wait(lambda: said==[None]) and w.send(do="answer",question=old,answer="yes")["doing"]=="late"
    w.a.then=lambda t: risky(w,said,"Pay 500?"); new=w.send(do="ask",text="b",once="2"); assert new["question"]!=old
    for q in (old,"",None,"q0"): assert w.send(do="answer",question=q,answer="yes")["doing"]=="late"
    assert said==[None] and w.a.question=="yesno" and not w.a.reply(True,old) and not w.a.answered.is_set()
def test_only_a_clear_yes_counts(w):
    said=[]; w.a.then=lambda t: risky(w,said,timeout=1.5); q=w.send(do="ask",text="a",once="1")["question"]
    for v in ("","maybe",None,1,True,["yes"],{"v":"yes"}): assert post(w.home.web_port,{"do":"answer","question":q,"answer":v},w.secret)[0]==400
    assert not said and wait(lambda: said==[None])          # nobody answered: that is not a yes
def test_new_words_are_not_an_answer(w):
    said=[]; w.a.then=lambda t: risky(w,said,"Send it to Dan?"); w.send(do="ask",text="a",once="1"); r=w.send(do="ask",text="send it",once="2"); assert r["doing"]=="ask" and "Send it to Dan?" in r["text"] and w.a.commands()==["a"] and not said
    w.send(do="ask",text="stop",once="3"); assert w.a.commands()==["a","stop"]
def shortcut(w,text,taps,once):
    """The Shortcut from the guide, step by step."""
    r=w.send(do="ask",text=text,once=once); shown=[]; answer=""
    for _ in range(15):
        if r["more"]!="yes": return r["text"],shown
        if r["doing"]=="ask": shown.append(r["text"]); answer=taps.pop(0)
        r=w.send(do="next",job=r["job"],question=r["question"],answer=answer)
    return "Still working",shown
def test_the_shortcut(w):
    said=[]
    def then(t): threading.Timer(1,lambda: risky(w,said,i=5)).start(); w.task(5); threading.Timer(1.2,lambda: w.a.tasks.pop(0)).start()
    w.a.then=then; assert shortcut(w,"delete the file",["maybe","yes"],"1")==("Done",["Delete it?"]*2) and said==[True]          # not understood: it asks again
    w.a.then=lambda t: risky(w,said,"Pay?"); assert shortcut(w,"pay",["no"],"2")==("Done",["Pay?"]) and said==[True,False]
    w.a.then=lambda t: risky(w,said,"Which Dan?","text"); assert shortcut(w,"call Dan",["כהן"],"3")[0]=="Done" and said[-1]=="כהן"
    w.a.then=lambda t: w.task(9); assert shortcut(w,"a long one",[],"4")[0]=="Still working"
def test_an_old_answer_does_not_stick(w):
    """The Shortcut still has its last "yes" in hand when the next question comes."""
    said=[]; w.a.then=lambda t: risky(w,said,"Pay?"); r=w.send(do="ask",text="pay",once="1"); r=w.send(do="next",job=r["job"],question="",answer="yes"); assert r["doing"]=="ask" and not said and w.send(do="next",job=r["job"],question="q0",answer="yes")["doing"]=="late" and not said
def test_stop_and_wake(w):
    w.a.then=lambda t: w.task(); r=w.send(do="ask",text="a",once="1"); assert w.send(do="stop")["doing"]=="stopped" and ("stop",) in w.a.did; w.a.ui("stopped",busy=True); assert w.send(do="state",job=r["job"])["doing"]=="stopped"
    w.home.wrist.jobs.clear(); w.a.tasks.clear(); w.a.asleep=True; assert w.send(do="state")["doing"]=="asleep" and w.send(do="wake")["doing"]=="idle" and not w.a.asleep
def test_strangers(w):
    p=w.home.web_port; m={"do":"ask","text":"x","once":"1"}; phone,token=w.home.keys.add("iPhone")
    for s in ("","x",w.secret[:-1],token,"é"): assert post(p,m,s)[0]==401
    assert post(p,m,w.secret,host="evil.example")[0]==403 and post(p,m,w.secret,extra="Tailscale-Funnel-Request: ?1\r\n")[0]==403 and post(p,m,w.secret,extra="Origin: https://pc.tail1234.ts.net\r\n")[0]==403 and post(p,m,w.secret,how="GET")[0]==405
    assert Phone(p,{"t":"hello","id":phone,"token":w.secret}).until("no") and not w.a.commands()          # and the watch is not a phone
    assert w.secret not in "".join(f.read_text() for f in w.home.keys.dir.glob("*.json"))
def test_nonsense(w):
    p,s=w.home.web_port,w.secret
    for raw in (b"",b"{",b"[1]",b"\xff\xfe",b"["*9000,b'{"do":"format"}',b'{"do":"ask","text":"x"}',b'{"do":["ask"]}'): assert post(p,None,s,raw=raw)[0]==400
    assert post(p,None,s,raw=b" "*(T.BODY+1))[0]==413 and post(p,None,s,raw=b"",extra="Content-Length: 99999999999999999999\r\n")[0]==413 and post(p,None,s,raw=b"",extra="Content-Length: -5\r\n")[0]==411 and post(p,None,s,raw=b"0\r\n\r\n",extra="Transfer-Encoding: chunked\r\n")[0]==411
    assert not w.a.commands() and w.send(do="state")["doing"]=="idle"
def test_not_too_many(w,monkeypatch):
    monkeypatch.setattr(T,"A_MINUTE",3); assert [post(w.home.web_port,{"do":"stop"},w.secret)[0] for _ in range(5)]==[200]*3+[429]*2; got=[]
    ts=[threading.Thread(target=lambda: got.append(post(w.home.web_port,{},"x")[0])) for _ in range(9)]; [t.start() for t in ts]; [t.join() for t in ts]; assert sorted(got)==[401]*4+[429]*5
def test_the_phone_stays_and_decides_about_the_watch(w):
    c=join(w.home); c.send({"t":"watch","do":"look"}); m=c.until("watch"); assert m["since"] and "secret" not in m; c.send({"t":"watch","do":"new"}); new=c.until("watch")["secret"]; p=w.home.web_port
    assert post(p,{"do":"state"},w.secret)[0]==401 and post(p,{"do":"ask","text":"hi","once":"1"},new)[0]==200 and w.home.connected=="iPhone"; c.send({"t":"ping","at":1}); assert c.until("pong")
    w.a.then=lambda t: w.task(); got=[]; t=threading.Thread(target=lambda: got.append(post(p,{"do":"ask","text":"b","once":"2"},new)[0])); t.start(); assert wait(lambda: len(w.a.commands())==2)
    c.send({"t":"watch","do":"drop"}); assert c.until("watch")["since"]==""; t.join(); assert got==[401] and post(p,{"do":"state"},new)[0]==401 and w.home.connected=="iPhone" and w.home.keys.phones
def test_forgetting_all_phones_forgets_the_watch(w): w.home.forget(); assert post(w.home.web_port,{"do":"state"},w.secret)[0]==401 and not w.home.keys.watch_file.exists()
def test_dormant(door):
    p=door.d.web.port; assert post(p,{"do":"wake"},"x")[0]==401; s=door.d.keys.add_watch(); assert post(p,{"do":"state"},s)[1]["doing"]=="asleep" and post(p,{"do":"stop"},s)[1]["doing"]=="asleep" and post(p,{"do":"dance"},s)[0]==400; time.sleep(.6); assert not door.starts
    assert post(p,{"do":"ask","text":"hi","once":"1"},s)[1]["doing"]=="waking" and wait(lambda: door.starts==1) and wait(lambda: door.d.web is None); time.sleep(.2); assert door.starts==1
