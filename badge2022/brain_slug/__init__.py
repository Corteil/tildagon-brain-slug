# Brain Slug: a TiDAL (2022 EMF badge) launcher app that answers line commands on its
# USB serial port, for a Tildagon host on J8 (or a computer). Same commands as
# ../responder.py. Polls stdin from a scheduler timer, so buttons and Back still work.
from tidal import *
from app import TextApp
from scheduler import get_scheduler
import sys, time, uselect

QUIET_MS = 250    # redraw the screen only after this long without a command


def handle(cmd):
    parts = cmd.split()
    if not parts:
        return "ERR empty"
    if parts[0] == "PING":
        return "PONG"
    if parts[0] == "ADD" and len(parts) == 3:
        try:
            return "OK %d" % (int(parts[1]) + int(parts[2]))
        except ValueError:
            return "ERR number"
    if parts[0] == "TICKS":
        return "OK %d" % time.ticks_ms()
    return "ERR unknown"


class BrainSlug(TextApp):
    """Serves commands in its own loop while it is on screen; Back (front button) leaves.

    Not on a scheduler periodic timer: run that way (2026-12-05) it answered two
    commands, then the whole badge wedged (no Ctrl-C) on the third. The same tick
    in a plain loop at the REPL answered everything, so the loop is ours.
    """
    TITLE = "Brain Slug"
    BG = BLACK
    FG = GREEN

    def on_start(self):
        super().on_start()
        self.buf = ""
        self.count = 0
        self.last = ""
        self.poll = uselect.poll()
        self.poll.register(sys.stdin, uselect.POLLIN)

    def on_activate(self):
        super().on_activate()
        sched = get_scheduler()
        was = sched.sleep_enabled
        sched.sleep_enabled = False  # not set_sleep_enabled(): it prints on our serial line
        self.draw()
        dirty = False
        last = time.ticks_ms()
        try:
            while BUTTON_FRONT.value():  # pulled up: 0 while pressed
                now = time.ticks_ms()
                if self.tick():
                    dirty = True
                    last = now
                elif dirty and time.ticks_diff(now, last) > QUIET_MS:
                    self.draw()      # 40-80 ms: only once the commands stop
                    dirty = False
                time.sleep_ms(2)
        finally:
            sched.sleep_enabled = was
        while not BUTTON_FRONT.value():
            time.sleep_ms(10)        # wait for release so the launcher doesn't see it
        self.navigate_back()

    def draw(self):
        w = self.window
        w.println("Waiting on USB", 0)
        w.println("Answered: %d" % self.count, 1)
        w.println(self.last[:20], 2)

    def tick(self):
        """Read what has arrived; answer each whole line. True if anything was answered."""
        got = False
        while self.poll.poll(0):
            ch = sys.stdin.read(1)
            if ch in ("\n", "\r"):
                if self.buf:
                    reply = handle(self.buf)
                    sys.stdout.write(reply + "\n")
                    self.count += 1
                    self.last = self.buf + " " + reply
                    self.buf = ""
                    got = True
            elif ch >= " " and len(self.buf) < 200:
                self.buf += ch      # control bytes (REPL leftovers) are dropped
        return got


main = BrainSlug
