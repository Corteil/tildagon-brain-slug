# Pairing for Brain Slug's Wi-Fi link: only a badge paired by a joystick press on the
# TiDAL may send it commands (USB in J8 is trusted: being plugged in is enough).
#   PAIR <badge id>          ask to pair; "WAIT" while the TiDAL asks its owner, then
#                            "OK <key>" once the joystick is pressed (send it again
#                            every second or so); "ERR busy" if another badge is asking
#   HELLO <badge id> <key>   start a session from this address: "OK" or "ERR not paired"
# Without a session only PING, PAIR and HELLO are answered. Holding the joystick for
# 3 s forgets every paired badge.
import os, json, time, ubinascii

PAIRS = "/brain_slug_pairs.json"   # outside the app folder, so updates keep it
ASK_MS = 30000                     # how long the TiDAL asks before giving up
KEEP_MS = 60000                    # how long "OK <key>" is repeated after the press


class Pairing:
    def __init__(self):
        try:
            with open(PAIRS) as f:
                self.pairs = json.load(f)       # badge id -> key
        except (OSError, ValueError):
            self.pairs = {}
        self.sessions = {}                       # address -> badge id
        self.asking = None                       # (badge id, give up at)
        self.granted = {}                        # badge id -> (key, stop repeating at)

    def save(self):
        with open(PAIRS, "w") as f:
            json.dump(self.pairs, f)

    def allowed(self, addr):
        return addr in self.sessions

    def prompt(self):
        """The badge id being asked about, or None."""
        if self.asking and time.ticks_diff(self.asking[1], time.ticks_ms()) <= 0:
            self.asking = None
        return self.asking[0] if self.asking else None

    def handle(self, parts, addr):
        """Answer PAIR or HELLO; None for anything else."""
        now = time.ticks_ms()
        if parts[0] == "PAIR" and len(parts) == 2:
            badge = parts[1][:8]
            got = self.granted.get(badge)
            if got and time.ticks_diff(got[1], now) > 0:
                return "OK " + got[0]
            asking = self.prompt()
            if asking and asking != badge:
                return "ERR busy"
            if not asking:
                self.asking = (badge, time.ticks_add(now, ASK_MS))
            return "WAIT"
        if parts[0] == "HELLO" and len(parts) == 3:
            if self.pairs.get(parts[1]) == parts[2]:
                self.sessions[addr] = parts[1]
                return "OK"
            return "ERR not paired"
        return None

    def confirm(self):
        """Joystick pressed: pair the badge being asked about."""
        badge = self.prompt()
        if badge is None:
            return None
        key = ubinascii.hexlify(os.urandom(8)).decode()
        self.pairs[badge] = key
        self.save()
        self.granted[badge] = (key, time.ticks_add(time.ticks_ms(), KEEP_MS))
        self.asking = None
        return badge

    def clear(self):
        """Joystick held: forget every badge."""
        self.pairs = {}
        self.sessions = {}
        self.granted = {}
        self.asking = None
        self.save()
