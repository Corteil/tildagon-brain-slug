# Scripts for Brain Slug (this file isn't called scripts.py: the scripts/ folder next to
# it would be imported in its place): small Python files a Tildagon puts on the TiDAL (with PUT,
# into scripts/ in the app's folder) and then runs by name, so a badge app can bring
# its own work for the TiDAL without a new Brain Slug.
#
#   RUN <name> [args...]    load scripts/<name>.py and call its run(args) (args: the
#                           words after the name, as strings). Its return value is the
#                           reply: text starting OK or ERR as it is, anything else gets
#                           "OK " in front. An exception -> "ERR <name>: <message>".
#
# A script is loaded once and kept (with its globals, so it can hold state between
# runs); forget() drops them all, which Brain Slug calls whenever a file arrives, so a
# new copy of a script is used at once. Script example:
#
#   def run(args):
#       return "OK %d" % sum(int(a) for a in args)
import os

try:
    from .updater import APP_DIR
except ImportError:
    from updater import APP_DIR

DIR = APP_DIR + "/scripts"


class Scripts:
    def __init__(self, folder=DIR):
        self.dir = folder
        self.loaded = {}         # name -> the script's globals
        try:
            os.mkdir(self.dir)
        except OSError:
            pass                 # there already

    def forget(self):
        self.loaded = {}

    def names(self):
        try:
            return sorted(n[:-3] for n in os.listdir(self.dir) if n.endswith(".py"))
        except OSError:
            return []

    def load(self, name):
        g = self.loaded.get(name)
        if g is None:
            if not name or "/" in name or "." in name:
                raise ValueError("bad name")
            path = "%s/%s.py" % (self.dir, name)
            try:
                with open(path) as f:
                    source = f.read()
            except OSError:
                raise ValueError("no script " + name)
            g = {"__name__": name, "__file__": path}
            exec(source, g)
            if "run" not in g:
                raise ValueError("no run() in " + name)
            self.loaded[name] = g
        return g

    def handle(self, parts):
        """RUN <name> [args...]; None for any other command."""
        if parts[0] != "RUN":
            return None
        if len(parts) < 2:
            return "ERR args"
        name = parts[1]
        try:
            reply = self.load(name)["run"](parts[2:])
        except Exception as e:
            return "ERR %s: %s" % (name, e)
        reply = "" if reply is None else str(reply)
        if reply.startswith("OK") or reply.startswith("ERR"):
            return reply
        return ("OK " + reply).rstrip()
