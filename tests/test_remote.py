"""The phone's side door, with the app's own Java connection code against it. Only on 127.0.0.1; no real mouse, screen or microphone."""
import json, shutil, socket, ssl, struct, subprocess, threading, time, types, wave
from pathlib import Path
import numpy as np, pytest
from glide import desktop as D, intent as I, remote as R
from glide.config import DEFAULTS
from glide.sound import Stream
ROOT=Path(__file__).resolve().parent.parent; WAV=ROOT/"tests/speech.wav"
def wait(f,t=5):
    e=time.time()+t
    while time.time()<e:
        if f(): return True
        time.sleep(.01)
    return False
class Agent:
    """Only what the phone touches."""
    def __init__(s):
        s.did=[]; s.tasks=[]; s.waiting=[]; s.gone=s.asleep=False; s.about=""; s.question=None; s.asking=""; s.mine={}; s.partial={}; s.live={}; s.lock=threading.RLock(); s.user=types.SimpleNamespace(lock=threading.Lock(),last=0.0,keyed=0.0); s.hands=D.Hands(s.user)
        s.ui=lambda n,**k: s.did.append((n,k))
    def quick(s,t): return False
    def hold(s,t): return False
    def other(s,u,t): pass
    def wake(s): s.asleep=False
    def heard_partial(s,u,t,p=False): s.did.append(("part",t))
    def heard(s,u,t): s.did.append(("heard",t))
    def command(s,t): s.did.append(("command",t))
    def reply(s,v): s.did.append(("reply",v))
    def stop_all(s): s.did.append(("stop",))
class Played:
    """A quiet, a tone, a quiet: instead of what the PC really plays."""
    made=[]
    def __init__(s): s.t=time.time(); s.sent=0; s.shut=False; Played.made.append(s)
    def read(s):
        n=int((time.time()-s.t)*48000)-s.sent; t=np.arange(s.sent,s.sent+n)/48000; s.sent+=n; return np.repeat((np.sin(t*2*np.pi*440)*9000*((t>.2)&(t<1))).astype("<i2"),2).tobytes()
    def close(s): s.shut=True
class Stt:
    unsure=clear=False; spoke="en"
    def language(s,a): return "en"
    def text(s,a,l,final=False): return "open the window" if final else "open the"
class Grab:
    width,height=D.PW,D.PH
    def __init__(s): s.n=0
    def __call__(s):
        s.n+=1; a=np.zeros((D.PH,D.PW,4),np.uint8); a[:,:,1]=40; a[100:200,(s.n*20)%(D.PW-200):][:,:100,2]=255; a[D.PH//2+90:D.PH//2+150,D.PW//2+90+(s.n%9)*10:][:,:60]=200; g=types.SimpleNamespace(width=D.PW,height=D.PH,raw=bytearray(a.tobytes())); return g
@pytest.fixture(scope="module")
def keys(tmp_path_factory): return tmp_path_factory.mktemp("k")
@pytest.fixture
def home(keys,monkeypatch):
    out=[]; monkeypatch.setattr(R.Touch,"out",lambda s,*e: (s.mine(),out.append([(i.type,i.u.mi.flags,i.u.mi.data) if i.type==0 else (1,i.u.ki.vk,i.u.ki.scan,i.u.ki.flags) for i in e])))
    monkeypatch.setattr(D.k32,"SetThreadExecutionState",lambda v: 1,raising=False); monkeypatch.setattr(D,"cursor",lambda: (5,5))
    a=Agent(); desk=types.SimpleNamespace(held=False); (keys/"phones.json").unlink(missing_ok=True); p=R.Phone(dict(DEFAULTS,phone_port=0),a,Stt(),desk,a.ui,R.Keys(keys),"127.0.0.1",Grab(),lambda *x: Stream(*x,source=Played)); p.out=out; p.start(); yield p; p.stop(); p.ear.stopping=True
class Client:
    def __init__(s,p,first=None):
        c=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname=False; c.verify_mode=ssl.CERT_NONE; s.s=c.wrap_socket(socket.create_connection(("127.0.0.1",p.port),5)); s.s.settimeout(5); first and s.send(first)
    def send(s,m,kind="J"): b=m if isinstance(m,bytes) else json.dumps(m).encode(); s.s.sendall(struct.pack(">IB",len(b)+1,ord(kind))+b)
    def read(s):
        def n(k):
            b=b""
            while len(b)<k:
                x=s.s.recv(k-len(b))
                if not x: raise EOFError
                b+=x
            return b
        l,k=struct.unpack(">IB",n(5)); return chr(k),n(l-1)
    def until(s,t,secs=5):
        e=time.time()+secs
        while time.time()<e:
            k,b=s.read()
            if k=="J" and (m:=json.loads(b))["t"]==t: return m
        raise AssertionError("no "+t)
def join(p,name="Phone"): i,t=p.keys.add(name); c=Client(p,{"t":"hello","id":i,"token":t}); c.ok=c.until("ok"); return c
def flags(p): return [[e[1] for e in x] for x in p.out]

def test_the_app_itself(home,tmp_path):
    """Compiles Link.java and Finder.java and lets them pair, watch, touch, talk and break off."""
    if not shutil.which("javac"): pytest.skip("no Java here")
    src=ROOT/"phone/app/src/main/java/com/glide/phone"; r=subprocess.run(["javac","-encoding","UTF-8","-sourcepath",str(ROOT/"phone/test/json"),"-d",str(tmp_path),str(src/"Link.java"),str(src/"Finder.java"),str(ROOT/"phone/test/LinkTest.java")],capture_output=True,text=True); assert not r.returncode,r.stderr
    r=subprocess.run(["java","-Dfile.encoding=UTF-8","-cp",str(tmp_path),"LinkTest",str(home.port),home.new_code(),str(WAV)],capture_output=True,encoding="utf-8",errors="replace",timeout=60); print(r.stdout,r.stderr[-2000:]); assert not r.returncode,r.stdout+r.stderr
    f=flags(home); assert [0x8001,2,4] in f and [0x8001,2] in f and f[-1]==[4]        # the last one: the button that was down when the line broke
    typed=[e for x in home.out for e in x if e[0]==1]; assert [k[1] for k in typed[:4]]==[17,67,67,17] and "".join(chr(k[2]) for k in typed[4:] if k[3]==4)==("שלום a\ud83d\ude42") and typed[-1][1]==13
    d=home.agent.did; assert ("command","open notepad") in d and ("heard","open the window") in d and wait(lambda: not home.desk.held and not home.now)
    assert [k["name"] for k in home.keys.phones.values()]==["Test phone"]
def test_strangers(home):
    home.keys.add("x"); i=next(iter(home.keys.phones))
    for m in ({"t":"hello","id":i,"token":"no"},{"t":"hello","id":"nobody","token":""},{"t":"pair","nonce":"a"*32,"proof":"b"},{"t":"click","x":1,"y":1},[1],{"t":"hello"}):
        c=Client(home,m)
        try: k,b=c.read(); assert json.loads(b)["t"]=="no"
        except (EOFError,OSError): pass
    c=Client(home); c.s.sendall(struct.pack(">IB",50_000_000,74)+b"x")
    with pytest.raises((EOFError,OSError)): c.read()
    assert not home.out and not home.now and not home.agent.did
def test_a_code_does_not_last(home):
    code=home.new_code().replace("-",""); n="ab"*16; good=lambda: {"t":"pair","name":"P","nonce":n,"proof":R.proof(code,"phone",home.keys.fp,n)}
    for _ in range(R.TRIES): assert Client(home,{"t":"pair","nonce":n,"proof":"00"}).until("no")["why"]=="code"
    assert Client(home,good()).until("no")          # right, but after too many wrong ones
    code=home.new_code().replace("-",""); home.code[1]=0; assert Client(home,good()).until("no")
    code=home.new_code().replace("-",""); m=good(); m["proof"]=R.proof(code,"phone","11"*32,n); assert Client(home,m).until("no")      # somebody in between shows another key
    c=Client(home,good()); p=c.until("paired"); assert p["proof"]==R.proof(code,"pc",home.keys.fp,n) and c.until("ok") and "token" not in (home.keys.dir/"phones.json").read_text()
def test_only_near_addresses(): assert all(map(R.near,("192.168.1.20","10.0.0.9","127.0.0.1","100.101.5.6","172.20.1.1"))) and not any(map(R.near,("8.8.8.8","172.40.1.1","100.200.1.1","::1","","x")))
def test_a_second_phone_takes_over_and_forgetting_closes(home):
    a=join(home,"A"); b=join(home,"B"); assert a.until("gone") and wait(lambda: home.connected=="B"); home.forget()
    with pytest.raises((EOFError,OSError)):
        while True: b.read()
    assert wait(lambda: not home.now) and home.keys.phones=={}
def test_news(home):
    c=join(home); home.news("acting",{"text":"click Save","kind":"click"}); assert c.until("doing")["s"]=="busy"; home.news("done",{"text":""}); assert c.until("doing")["s"]=="done"
    home.news("answer",{"text":"צהריים"}); assert c.until("answer")["text"]=="צהריים"; home.news("question",{"text":"Delete it?","kind":"yesno"}); assert c.until("ask")["kind"]=="yesno"
    home.agent.question="yesno"; c.send({"t":"reply","v":False}); c.send({"t":"stop"}); assert wait(lambda: ("stop",) in home.agent.did) and ("reply",False) in home.agent.did
def sound(c,slow=0.004):
    with wave.open(str(WAV)) as w: b=w.readframes(w.getnframes())
    for i in range(0,len(b),1000): c.send(b[i:i+1000],"A"); time.sleep(slow)
def test_talking(home):
    c=join(home); home.agent.asleep=True; c.send({"t":"talk","on":True,"held":True}); assert wait(lambda: home.desk.held); sound(c); time.sleep(.3); assert not any(x[0]=="heard" for x in home.agent.did)
    t=time.time(); c.send({"t":"talk","on":False}); m=c.until("words")
    while not m.get("end"): m=c.until("words")
    assert m["text"]=="open the window" and time.time()-t<1 and not home.agent.asleep and [x for x in home.agent.did if x[0]=="heard"]==[("heard","open the window")] and "yes" in home.agent.mine.values(); assert wait(lambda: not home.desk.held)
    c.send({"t":"talk","on":True,"held":True}); c.send(b"\0"*32000,"A"); c.send({"t":"talk","on":False}); assert c.until("words")=={"t":"words","text":"","end":True}
@pytest.mark.parametrize("codec,kind,rate",[("aac","mp4",44100),("libopus","webm",48000)])
def test_a_recording_when_nothing_came_live(home,codec,kind,rate):
    """The iPhone's live sound is sometimes stuck; then the whole talk comes as a file."""
    import av, io
    with wave.open(str(WAV)) as w: a=np.frombuffer(w.readframes(w.getnframes()),"<i2").reshape(1,-1)
    out=io.BytesIO(); o=av.open(out,"w",format=kind); s=o.add_stream(codec,rate=rate,layout="mono"); f=av.AudioFrame.from_ndarray(a.copy(),format="s16",layout="mono"); f.sample_rate=16000; r=av.AudioResampler(format="fltp" if codec=="aac" else "s16",layout="mono",rate=rate,frame_size=s.codec_context.frame_size or 960)
    for x in [*r.resample(f),*r.resample(None)]: [o.mux(p) for p in s.encode(x)]
    [o.mux(p) for p in s.encode(None)]; o.close(); b=out.getvalue(); c=join(home); c.send({"t":"talk","on":True,"held":True}); [c.send(b[i:i+48000],"M") for i in range(0,len(b),48000)]; c.send({"t":"mic","text":"0 blocks"}); c.send({"t":"talk","on":False}); m=c.until("words")
    while not m.get("end"): m=c.until("words")
    assert m["text"]=="open the window" and wait(lambda: not home.desk.held)
def test_a_broken_recording_is_not_the_end(home):
    c=join(home); c.send({"t":"talk","on":True,"held":True}); c.send(b"nonsense"*99,"M"); c.send({"t":"talk","on":False}); assert c.until("words")=={"t":"words","text":"","end":True} and wait(lambda: not home.desk.held); c.send({"t":"talk","on":True,"held":True}); sound(c); c.send({"t":"talk","on":False}); assert wait(lambda: ("heard","open the window") in home.agent.did)
def test_half_a_sentence_is_not_carried_out(home):
    c=join(home); c.send({"t":"talk","on":True,"held":True}); sound(c); assert wait(lambda: home.ear._buf is not None and any(x[0]=="part" for x in home.agent.did)); job=types.SimpleNamespace(stop=threading.Event()); home.agent.live[home.ear._uid]=job; c.s.close()
    assert wait(lambda: not home.now and not home.desk.held) and job.stop.is_set(); time.sleep(.4); assert not any(x[0]=="heard" for x in home.agent.did)
def test_slow_line_gets_smaller_pictures():
    e=R.Eyes(Grab()); v={"on":True,"w":1920}; big=len(e.look(v)[4]); [e.took(.5) for _ in range(9)]; assert e.level==0 and len(e.look(v)[4])<big; [e.took(.05) for _ in range(300)]; assert e.level==len(e.LEVELS)-1
    still=Grab()(); e=R.Eyes(lambda: still); assert e.look(v) and e.look(v) is None and e.look({"on":True,"w":800}); z=dict(v,x0=.5,x1=.7,y0=.5,y1=.7); e.look(z); r=e.look(z) or e.look(z); assert e.look(z) is None
@pytest.mark.parametrize("s,on",[("connect my phone",True),("Claude, pair the phone.",True),("תחבר את הטלפון שלי",True),("תתחבר לטלפון",True),("connect my phone to the speaker",False),("call my phone",False)])
def test_said(s,on): assert I.phone_order(I.strip_name(s,DEFAULTS["name_aliases"]) or s)==on
def test_nothing_stays_pressed_when_windows_takes_only_half(home,monkeypatch):
    sent=[]; monkeypatch.undo(); monkeypatch.setattr(R.Touch,"out",lambda s,*e: (sent.append([i.u.mi.flags for i in e]),False)[1]); t=R.Touch(home.agent.hands,home.agent.user,lambda: None); t.do({"t":"click","x":1,"y":1}); assert sent[-1]==[4]
    t.do({"t":"down","x":1,"y":1,"b":"right"}); assert t.down=={"right"}; t.drop(); assert sent[-1]==[16]
def test_the_last_sentence_does_not_leak_into_the_next(home):
    c=join(home); c.send({"t":"talk","on":True,"held":True}); sound(c,0); c.send({"t":"talk","on":False}); assert wait(lambda: not home.desk.held and home.ear.sound.empty()); c.send({"t":"talk","on":True,"held":True}); assert wait(lambda: home.desk.held) and not len(home.ear._ring)
def test_the_pcs_sound(home):
    c=join(home); Played.made.clear(); c.send({"t":"sound","on":True,"as":"pcm"}); got=[]
    while not got or len(got[-1])>1:
        k,b=c.read()
        if k=="S": got.append(b)
    a=np.frombuffer(b"".join(b[1:] for b in got),"<i2")[::2]; assert all(b[0]==1 for b in got) and len(got[0])==3841 and abs(np.abs(np.fft.rfft(a[:38400])).argmax()*48000/38400-440)<3 and 2.2<len(a)/48000<2.6
    c.send({"t":"sound","on":True}); assert wait(lambda: len(Played.made)==2 and Played.made[0].shut) and not Played.made[1].shut
    while True:
        k,b=c.read()
        if k=="S": break
    assert b[0]==0 and 1<len(b)<1500; c.send({"t":"sound","on":False}); assert wait(lambda: Played.made[1].shut and home.now.sound is None)
    c.send({"t":"sound","on":True}); assert wait(lambda: len(Played.made)==3); c.s.close(); assert wait(lambda: Played.made[2].shut and not home.now)
def test_no_sound_is_said(home,monkeypatch):
    def broken(): raise OSError("no such thing")
    monkeypatch.setattr("glide.sound.Stream.WAIT",.01); home.sounds=lambda *x: Stream(*x,source=broken); c=join(home); c.send({"t":"sound","on":True}); assert c.until("sound")["bad"] and wait(lambda: home.now)
