"""Saved voice shortcuts. The ones here are made up for the tests: none come with Glide."""
import json, os, threading, time, pytest
from glide import agent as AG, config, desktop as D
from glide.config import DEFAULTS
from glide.shortcuts import Shortcuts
from test_agent import rig, wait, idle
WORK={"name":"Work","say":["Start work mode!","תפעיל מצב עבודה"],"steps":[{"open":"Spotify"},{"open":"Notepad"}]}
@pytest.fixture
def make(rig,monkeypatch):
    def go(saved,script={},**k):
        monkeypatch.setitem(DEFAULTS,"voice_shortcuts",saved); mode=k.pop("mode","all"); a=rig(script,**k); a.cfg["listen_mode"]=mode; return a
    return go
def test_none_built_in(): assert DEFAULTS["voice_shortcuts"]==[] and not Shortcuts([]).by and not Shortcuts([]).begins("open") and not Shortcuts([]).find("")
def test_matches_whole_sentence_only():
    s=Shortcuts([WORK]); assert not s.problems
    for t in ("start work mode","Please start work mode now.","תפעיל מצב עבודה בבקשה"): assert s.find(t)["name"]=="Work"
    for t in ("start work mode and play music","work mode","do not start work mode",""): assert not s.find(t)
    assert s.begins("start work") and not s.begins("start wo") and not s.begins("start work mode and")
@pytest.mark.parametrize("bad",["x",{},{"name":"A"},{"name":"A","say":[],"steps":[{"open":"x"}]},{"name":"A","say":"go","steps":[{"open":"x"}]},{"name":"A","say":["stop"],"steps":[{"open":"x"}]},{"name":"A","say":["please stop everything"],"steps":[{"open":"x"}]},{"name":"A","say":["go to sleep"],"steps":[{"open":"x"}]},
    {"name":"A","say":["start work mode"],"steps":[{"open":"x"}]},{"name":"A","say":["go"],"steps":[]},{"name":"A","say":["go"],"steps":[{"fly":"x"}]},{"name":"A","say":["go"],"steps":[{"open":""}]}])
def test_bad_one_is_skipped_and_named(bad): s=Shortcuts([WORK,bad]); assert len(s.problems)==1 and "shortcut 2" in s.problems[0] and set(s.by)=={"start work mode","תפעיל מצב עבודה"}
def test_not_a_list(): assert Shortcuts({"a":1}).problems and not Shortcuts(None).by
def test_runs_all_steps_without_claude(make):
    a=make([WORK],auto=False); a.heard(1,"Start work mode."); assert wait(lambda: a.recent)
    assert a.opened==["Spotify","Notepad"] and not a.seen and ("done","") in a.ev and not a.halts and "Notepad" in a.recent[-1][2]
def test_name_only_needs_the_name(make):
    a=make([WORK],mode="name"); a.heard(1,"start work mode"); time.sleep(.1); assert not a.opened and not a.quick("start work mode")
    assert a.quick("Claude, start work mode"); a.heard(2,"Claude, start work mode"); assert wait(lambda: len(a.opened)==2)
def test_smart_needs_no_judge(make):
    a=make([WORK],judge=lambda t,c: False,mode="smart"); a.heard(1,"start work mode"); assert wait(lambda: len(a.opened)==2)
def test_other_language(make):
    a=make([WORK]); a.other(1,"תפעיל מצב עבודה"); a.heard(1,"tough ill mats of avoda"); assert wait(lambda: len(a.opened)==2) and not a.seen
def test_nothing_starts_on_half_of_it(make):
    a=make([dict(WORK,say=["open spotify and then notepad today"])])
    for p in ("open Spotify and","open Spotify and then","open Spotify and then notepad","open Spotify and then notepad today"): a.heard_partial(1,p); a.heard_partial(1,p,True)
    time.sleep(.1); assert not a.opened and not a.tasks; a.heard(1,"open Spotify and then notepad today"); assert wait(lambda: len(a.opened)==2) and not a.seen
def test_longer_one_gets_its_time(make):
    a=make([WORK,{"name":"B","say":["start work mode two"],"steps":[{"open":"Notepad"}]},{"name":"C","say":["stop music"],"steps":[{"open":"Notepad"}]}])
    assert not a.quick("start work mode") and a.quick("start work mode two") and a.quick("stop")
def test_more_words_go_to_claude(make):
    a=make([WORK],{"work":[['done "ok"']]}); a.heard(1,"start work mode but only the music"); assert idle(a) and a.seen and not a.opened
def test_missing_app_does_not_hold_up_the_rest(make):
    a=make([dict(WORK,steps=[{"open":"Zzyzx"},{"open":"Notepad"}])]); a.command("start work mode"); assert wait(lambda: a.recent)
    assert a.opened==["Notepad"] and any(n=="error" and "Work: could not open Zzyzx" in t for n,t in a.ev) and ("done","") not in a.ev
def test_web_address(make,monkeypatch):
    a=make([dict(WORK,steps=[{"open":"https://example.com/a"}])]); got=[]; monkeypatch.setattr(D,"launch",got.append); a.command("start work mode"); assert wait(lambda: got==[("site","https://example.com/a","https://example.com/a")])
def test_stop_ends_it_between_steps(make):
    a=make([WORK],mode="name"); a.command("start work mode"); assert wait(lambda: a.opened==["Spotify"]); a.heard(2,"Stop."); assert wait(lambda: a.recent); time.sleep(.4)
    assert a.opened==["Spotify"] and not a.halts and any(n=="stopped" for n,_ in a.ev) and ("done","") not in a.ev
def test_problem_is_told_at_the_start(make): assert any(n=="error" and "it has no steps" in t for n,t in make([dict(WORK,steps=[])]).ev)

# -- the other kinds of steps
def sc(*steps,say="go to it"): return {"name":"It","say":[say],"steps":list(steps)}
@pytest.fixture
def front(monkeypatch): monkeypatch.setattr(D,"window_of",lambda n: D.foreground())
def test_steps_are_read_as_claudes_own_commands():
    s=Shortcuts([sc({"open":" Notepad "},{"press":"Ctrl + N"},{"type":"Hi there "},{"wait":1.5},{"ask":"play jazz"})]); assert not s.problems
    assert s.find("go to it")["steps"]==[{"do":"open","what":"Notepad"},{"do":"key","key":"ctrl+n"},{"do":"type","text":"Hi there "},{"do":"wait","s":1.5},{"do":"spawn","text":"play jazz"}]
@pytest.mark.parametrize("step,why",[({"press":"ctrl+banana"},"unknown key"),({"press":5},"needs words"),({"type":""},"needs words"),({"wait":"2"},"seconds"),({"wait":True},"seconds"),({"wait":0},"seconds"),({"wait":900},"seconds"),({"fly":"x"},"there is no “fly”, only open, press"),({"open":"a","press":"b"},"must look like"),("open","must look like"),({},"must look like")])
def test_wrong_step_is_explained(step,why): p=Shortcuts([sc({"open":"Notepad"},step)]).problems; assert len(p)==1 and "It, step 2: " in p[0] and why in p[0]
def test_ask_only_at_the_end(): assert "last step" in Shortcuts([sc({"ask":"x"},{"open":"Notepad"})]).problems[0]
def test_open_press_type(make,front):
    a=make([sc({"open":"Notepad"},{"press":"ctrl+n"},{"type":"Dear all"})],auto=False); a.command("go to it"); assert wait(lambda: a.recent)
    assert a.opened==["Notepad"] and a.h.log==[("key","ctrl+n"),("type","Dear all")] and not a.seen and ("done","") in a.ev and not any(n=="question" for n,_ in a.ev)
def test_keys_go_to_the_front_window(make): a=make([sc({"press":"ctrl+s"})]); a.command("go to it"); assert wait(lambda: a.recent) and a.h.log==[("key","ctrl+s")]
def test_nothing_is_typed_when_the_window_never_came(make,monkeypatch):
    monkeypatch.setattr(AG.Agent,"APPEAR",.2); monkeypatch.setattr(D,"window_of",lambda n: None)
    a=make([sc({"open":"Notepad"},{"wait":.01},{"type":"secret plan"},{"open":"Spotify"})]); monkeypatch.setattr(D,"launch",lambda h: a.opened.append(h[1])); a.command("go to it"); assert wait(lambda: a.recent)
    assert a.h.log==[] and a.opened==["Notepad","Spotify"] and any(n=="error" and "could not open Notepad, type “secret plan”" in t for n,t in a.ev)
def test_nothing_is_typed_into_another_window(make,front,monkeypatch):
    a=make([sc({"open":"Notepad"},{"press":"ctrl+n"},{"wait":.01},{"type":"x"},{"ask":"go on"})]); real=a.h.press
    def press(k): real(k); threading.Timer(.15,lambda: monkeypatch.setattr(D,"foreground",lambda: {"hwnd":77,"title":"Popup","exe":"x.exe","pid":5})).start()
    a.h.press=press; a.command("go to it"); assert wait(lambda: a.recent); time.sleep(.1); assert a.h.log==[("key","ctrl+n")] and not a.seen and any(n=="error" and "type “x”" in t for n,t in a.ev)
def test_new_window_of_the_same_program_is_fine(make,front,monkeypatch):
    a=make([sc({"open":"Notepad"},{"press":"ctrl+n"},{"type":"x"})]); real=a.h.press
    def press(k): real(k); threading.Timer(.1,lambda: monkeypatch.setattr(D,"foreground",lambda: {"hwnd":77,"title":"New","exe":"notepad.exe","pid":999})).start()
    a.h.press=press; a.command("go to it"); assert wait(lambda: a.recent) and a.h.log==[("key","ctrl+n"),("type","x")]
@pytest.mark.parametrize("yes",[True,False])
def test_terminal_still_asks(make,monkeypatch,yes):
    a=make([sc({"type":"dir"},{"press":"enter"},{"open":"Notepad"})],yes=yes); monkeypatch.setattr(D,"foreground",lambda: {"hwnd":1,"title":"cmd","exe":"cmd.exe","pid":999}); a.command("go to it"); assert wait(lambda: a.recent)
    assert a.h.log==[("type","dir")]+[("key","enter")]*yes and a.opened==["Notepad"]*yes and any(n=="question" and "terminal" in t for n,t in a.ev)
def test_key_of_a_risky_button_asks(make,monkeypatch):
    a=make([sc({"press":"ctrl+b"})],yes=False); monkeypatch.setattr(D,"elements",lambda h: [{"n":1,"kind":"button","name":"Buy now","x":9,"y":9,"password":False,"keys":"ctrl+b"}]); a.command("go to it"); assert wait(lambda: a.recent) and a.h.log==[]
def test_password_field_is_refused(make,monkeypatch):
    a=make([sc({"type":"hunter2"})]); monkeypatch.setattr(D,"focused",lambda: {"name":"Password","kind":"field","password":True}); a.command("go to it"); assert wait(lambda: a.recent) and a.h.log==[] and any(n=="error" for n,_ in a.ev)
def test_ask_hands_over_to_claude(make):
    a=make([sc({"open":"Spotify"},{"ask":"play some jazz"})],{"some jazz":[['type "x"'],['done "ok"']]}); a.command("go to it"); assert wait(lambda: a.seen) and idle(a)
    assert a.opened==["Spotify"] and '"play some jazz"' in a.seen[0] and "saved shortcut It: did open Spotify" in a.seen[0] and a.h.log==[("type","x")]
def test_stop_during_a_wait(make):
    a=make([sc({"wait":30},{"type":"x"},{"ask":"y"})]); a.command("go to it"); assert wait(lambda: a.halts); a.heard(2,"Claude, stop."); assert wait(lambda: a.recent,2); time.sleep(.1); assert not a.h.log and not a.seen and not a.halts
def test_sentence_that_begins_with_write(make):
    a=make([sc({"type":"1 Main Street"},say="write my address")]); a.heard(1,"Write my address."); assert wait(lambda: a.recent) and a.h.log==[("type","1 Main Street")] and not a.seen and a.writing==0

# -- changed in settings.json while Glide runs
@pytest.fixture
def file(monkeypatch,tmp_path):
    f=tmp_path/"settings.json"; monkeypatch.setattr(config,"FILE",f); n=iter(range(1,99))
    def write(x): f.write_text(x if isinstance(x,str) else json.dumps(x),"utf-8"); os.utime(f,(next(n),)*2)
    write.at=f; return write
MUSIC=lambda what: [sc({"open":"Spotify"},{"ask":"play "+what},say="music time")]
def test_other_playlist_without_a_restart(make,file):
    file({"voice_shortcuts":MUSIC("Liked Songs")}); a=make(MUSIC("Liked Songs"),{"play":[['done "ok"']]})
    file({"voice_shortcuts":MUSIC("Gym")}); a.heard(1,"Music time."); assert wait(lambda: a.seen) and idle(a) and '"play Gym"' in a.seen[0]
def test_a_slip_in_the_file_keeps_the_old_ones(make,file):
    file({"voice_shortcuts":[WORK]}); a=make([WORK]); file('{"voice_shortcuts": [,]}'); a.command("start work mode"); assert wait(lambda: len(a.opened)==2)
    a.command("start work mode"); assert sum(n=="error" and "mistake" in t for n,t in a.ev)==1
def test_a_button_in_the_panel_does_not_undo_an_edit(file):
    file({"language":"en","voice_shortcuts":MUSIC("Liked Songs")}); cfg=config.load(); file({"language":"en","voice_shortcuts":MUSIC("Gym")})
    cfg["language"]="he"; config.save(cfg); assert config.read()=={"language":"he","voice_shortcuts":MUSIC("Gym")}
    file({"language":"en"}); config.save(cfg); assert config.read()=={"language":"he"}          # removed by hand stays removed
def test_broken_file_is_kept_aside(file):
    cfg=config.load(); file("{oops"); cfg["language"]="he"; config.save(cfg); assert config.read()=={"language":"he"} and file.at.with_suffix(".broken.json").read_text()=="{oops"
def test_saved_by_an_old_notepad(file): file("\ufeff{}"); assert config.read()=={}
