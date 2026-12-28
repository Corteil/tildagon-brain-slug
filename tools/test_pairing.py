# PC test of badge2022/brain_slug/pairing.py (the TiDAL side of pairing).
#   python3 tools/test_pairing.py
import sys, os, binascii, tempfile, time, types
sys.modules["ubinascii"] = binascii
time.ticks_ms = lambda: int(time.monotonic() * 1000)
time.ticks_add = lambda a, b: a + b
time.ticks_diff = lambda a, b: a - b
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(root, "badge2022", "brain_slug"))
import pairing
pairing.PAIRS = os.path.join(tempfile.mkdtemp(), "pairs.json")

p = pairing.Pairing()
A, B = ("192.168.4.2", 5000), ("192.168.4.3", 5000)
assert not p.allowed(A)
assert p.handle(["PAIR", "7C4F"], A) == "WAIT"
assert p.prompt() == "7C4F"
assert p.handle(["PAIR", "64E8"], B) == "ERR busy"          # one prompt at a time
assert p.handle(["PAIR", "7C4F"], A) == "WAIT"              # still asking
assert p.confirm() == "7C4F"                                # joystick press
reply = p.handle(["PAIR", "7C4F"], A)
assert reply.startswith("OK "), reply
key = reply[3:]
assert p.handle(["HELLO", "7C4F", "wrong"], A) == "ERR not paired"
assert p.handle(["HELLO", "7C4F", key], A) == "OK" and p.allowed(A)
assert not p.allowed(B)
# survives a reload (new Pairing reads the file); sessions do not
p2 = pairing.Pairing()
assert not p2.allowed(A)
assert p2.handle(["HELLO", "7C4F", key], A) == "OK"
# prompt times out
pairing.ASK_MS = 0
assert p2.handle(["PAIR", "64E8"], B) == "WAIT" and p2.prompt() is None and p2.confirm() is None
# hold to clear
p2.clear()
assert p2.handle(["HELLO", "7C4F", key], A) == "ERR not paired" and not p2.allowed(A)
assert pairing.Pairing().pairs == {}
print("pairing tests pass")
