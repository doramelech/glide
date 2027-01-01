from glide.intent import *
A = Apps([("Spotify","s"),("Google Chrome","c"),("Notepad","n"),("Notepad++","n2"),("Discord","d"),("Uninstall Foo","u"),("Windows PowerShell","p"),("Calculator","k")])
AL = ["claude","cloud","קלוד"]
def test_name():
    assert strip_name("Hey Claude, open Spotify", AL) == "open Spotify"
    assert strip_name("Cloud open chrome", AL) == "open chrome"
    assert strip_name("היי קלוד, תפתח כרום", AL) == "תפתח כרום"
    assert strip_name("I asked Claude about it", AL) is None
    assert strip_name("the cloud is down", AL) is None
    assert strip_name("open spotify", AL) is None
def test_early():
    assert early_open("open Spotify", A) is None
    assert early_open("open Spotify and", A)[2] == "s"
    assert early_open("Open Spatifi and play", A)[2] == "s"
    assert early_open("תפתח ספוטיפי ותנגן שירים", A)[2] == "s"
    assert early_open("don't open Spotify and", A) is None
    assert early_open("open uninstall foo and", A) is None
    assert early_open("open windows powershell and", A) is None
    assert early_open("open the YouTube website and", A)[0] == "site"
def test_instant():
    assert instant("Open Chrome.", A)[1][2] == "c"
    assert instant("open Spotify and play music", A) is None
    assert instant("Open Spotify, actually no, open YouTube instead.", A) is None
    assert instant("Scroll down.", A) == ("scroll","down")
    assert instant("open the door", A) is None
def test_words():
    assert is_stop("Stop.") and is_yes("כן") and is_no("Don't") and not is_yes("yes I told him")
    assert stable_prefix("open Spatifi and pl", "Open Spatifi and play my") == "Open Spatifi and"
def test_orders():
    for t, o in (("close yourself", ("self", "quit")), ("stop listening", ("self", "sleep")), ("debug mode on", ("debug", True)), ("תסגור את מצב דיבאג", ("debug", False)), ("hide yourself in screen share", ("share", False)), ("connect my phone", ("phone", True))): assert list(orders(t)) == [o]
    for t in ("", "open Spotify", "stop", "connect my phone to the speaker", "why is debug mode on"): assert not list(orders(t))
