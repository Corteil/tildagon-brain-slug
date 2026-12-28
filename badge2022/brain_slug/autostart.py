# Brain Slug's AUTO START setting: the TiDAL opens Brain Slug by itself when it starts.
#
# The firmware has no setting for that, and its boot.py (built in) always opens the
# launcher. Just before, boot.py imports emf_png (the EMF logo). The TiDAL looks in the
# root of its own storage before the built-in modules, so a file /emf_png.py is found
# first: it hands over the real logo and asks the launcher to open Brain Slug once the
# launcher is up. enable() writes that file, disable() deletes it; the file is the
# setting. No firmware change.
#
# Ways back if Brain Slug ever fails to start: hold A while the TiDAL starts (skips auto
# start once, the menu stays), or hold the front button (the firmware's recovery menu,
# which never imports emf_png).
import os

PATH = "/emf_png.py"
START_MS = 10000         # wait after the menu is up: starting the radio in the TiDAL's first
                         # seconds browned it out (reset cause 1) in a loop, even on USB

SOURCE = '''# Brain Slug auto start (written by Brain Slug's settings, AUTO START; delete this file
# to stop it). The TiDAL's boot.py imports emf_png (the logo) just before the launcher;
# this file is found first: it passes the real logo on and has the launcher open Brain
# Slug. Hold A while switching on to skip it once; hold the front button for the
# recovery menu.
import sys

DATA = %r   # a black pixel, in case the real logo can't be loaded

try:
    _path = sys.path[:]
    sys.path[:] = [".frozen"]            # the firmware's own emf_png
    sys.modules.pop("emf_png", None)
    try:
        import emf_png as _real
        DATA = _real.DATA
    finally:
        sys.path[:] = _path
except Exception as e:
    print("brain slug auto start: logo:", e)

try:
    import app_launcher
    _on_activate = app_launcher.Launcher.on_activate

    def _activate(self):
        _on_activate(self)
        if getattr(self, "_brain_slug_started", False):
            return
        self._brain_slug_started = True

        def go():
            try:
                import tidal
                if tidal.BUTTON_A.value() == 0:
                    print("brain slug auto start: skipped (A held)")
                    return
                self.launch("brain_slug", "main")
            except Exception as e:
                print("brain slug auto start:", e)

        self.after(%d, go)

    app_launcher.Launcher.on_activate = _activate
except Exception as e:
    print("brain slug auto start:", e)
'''

BLACK_PIXEL = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02'
               b'\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01'
               b'\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82')


def enabled():
    try:
        with open(PATH) as f:
            return "Brain Slug auto start" in f.read(200)
    except OSError:
        return False


def enable():
    if os_exists(PATH) and not enabled():
        raise OSError("%s is someone else's: left alone" % PATH)
    with open(PATH + ".new", "w") as f:
        f.write(SOURCE % (BLACK_PIXEL, START_MS))
    try:
        os.remove(PATH)
    except OSError:
        pass
    os.rename(PATH + ".new", PATH)


def disable():
    if enabled():
        os.remove(PATH)


def os_exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False
