# PC test of Brain Slug's RUN command (badge2022/brain_slug/slug_scripts.py) with the fractal
# demo's script.   python3 tools/test_scripts.py
import sys, os, types, shutil, tempfile, binascii

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.modules["ubinascii"] = binascii
sys.path[:0] = [os.path.join(root, "badge2022", "brain_slug"), os.path.join(root, "fractal_app")]
import slug_scripts as scripts, fractal

d = tempfile.mkdtemp()
s = scripts.Scripts(d + "/scripts")
assert os.path.isdir(d + "/scripts")
shutil.copy(os.path.join(root, "fractal_app", "fractal.py"), d + "/scripts/fractal.py")
open(d + "/scripts/add.py", "w").write("count = 0\ndef run(args):\n    global count\n    count += 1\n    return '%d %d' % (sum(int(a) for a in args), count)\n")
open(d + "/scripts/boom.py", "w").write("def run(args):\n    raise RuntimeError('bang')\n")
open(d + "/scripts/norun.py", "w").write("x = 1\n")

assert s.names() == ["add", "boom", "fractal", "norun"], s.names()
assert s.handle(["PING"]) is None
assert s.handle(["RUN"]) == "ERR args"
assert s.handle(["RUN", "add", "2", "3"]) == "OK 5 1"
assert s.handle(["RUN", "add", "1"]) == "OK 1 2"              # kept loaded: state stays
s.forget()
assert s.handle(["RUN", "add", "1"]) == "OK 1 1"              # loaded afresh
assert s.handle(["RUN", "boom"]) == "ERR boom: bang"
assert s.handle(["RUN", "norun"]).startswith("ERR norun: no run()")
assert s.handle(["RUN", "nothere"]).startswith("ERR nothere: no script")
assert s.handle(["RUN", "../x"]).startswith("ERR ../x: bad name")
assert s.handle(["RUN", "fractal", "INFO"]).startswith("OK viper 0 frac 14")

# the TiDAL's rows are the badge's rows
x0, y0, step = -2 * fractal.ONE, -fractal.ONE, fractal.ONE // 64
reply = s.handle(["RUN", "fractal", "0", str(x0), str(y0), str(step), "240", "8", "64"])
assert reply.startswith("OK "), reply[:60]
mine = bytearray(240 * 8 // 2)
fractal.rows(mine, 0, x0, y0, step, 240, 8, 64)
assert binascii.a2b_base64(reply[3:]) == bytes(mine)
reply = s.handle(["RUN", "fractal", "1", str(x0), str(y0), str(step), "240", "8", "64", "-13107", "2556"])
fractal.rows(mine, 1, x0, y0, step, 240, 8, 64, -13107, 2556)
assert binascii.a2b_base64(reply[3:]) == bytes(mine)
assert s.handle(["RUN", "fractal", "0", "0", "0", "1", "241", "1", "64"]) == "ERR size"
assert s.handle(["RUN", "fractal", "0", "x"]) == "ERR number"
# No module may share a name with a folder Brain Slug makes in its own folder: on the
# TiDAL the folder is imported instead (scripts.py vs scripts/ broke Brain Slug's
# restart, 2026-12-06)
here = os.path.join(root, "badge2022", "brain_slug")
for folder in ("scripts",):
    assert not os.path.exists(os.path.join(here, folder + ".py")), folder + ".py would be shadowed by " + folder + "/"
print("scripts tests pass")
