# Mandelbrot / Julia rows in fixed point, for the Brain Slug fractal demo. The same file
# is a module of the badge app (Tildagon, MicroPython 1.28) and a Brain Slug script on
# the TiDAL (1.18): the app copies it to the TiDAL's scripts/ and sends
#   RUN fractal kind x0 y0 step w h iters [jx jy]   ->  OK <base64 of the packed rows>
#   RUN fractal INFO                                ->  OK viper 1 frac 14 mhz 160 ...
#   RUN fractal FREQ <mhz>                          ->  OK <the MHz it was>: the clock
#                                                       (the app: 240 while it runs)
#
#   rows(out, kind, x0, y0, step, w, h, iters, jx, jy)
#
# fills out (bytearray of w*h//2) with a 4-bit colour per cell, two cells a byte (low
# nibble first): 0 = inside the set, 1..15 = how soon it escaped (cycled).
# Coordinates are integers in units of 1/2**FRAC: x0, y0 the top-left cell, step the
# distance between cells; jx, jy the Julia constant (kind 1), unused for Mandelbrot (0).
# Viper (machine-word integers) when the firmware has it, plain Python otherwise (PC).
import time
try:
    import ubinascii
except ImportError:
    import binascii as ubinascii
try:
    import machine
except ImportError:
    machine = None


def freq_mhz():
    try:
        return machine.freq() // 1000000
    except Exception:
        return 0
# Imports at the top, once: inside run() each one cost ~110 ms on the TiDAL (1.18 looks
# through its file system on every import), more than the maths
LOADED_AT = time.ticks_ms() if hasattr(time, "ticks_ms") else 0   # INFO reports it: shows whether the script stays loaded
FRAC = 14                # 32-bit words: |z| < 2 is checked before squaring, so x*x < 2**30
ONE = 1 << FRAC
MANDEL, JULIA = 0, 1

try:
    import micropython

    @micropython.viper
    def _rows(out, kind: int, x0: int, y0: int, step: int, w: int, h: int, iters: int,
              jx: int, jy: int) -> int:
        buf = ptr8(out)
        lim = 2 << 14
        four = 4 << 14
        i = 0
        py = y0
        for r in range(h):
            px = x0
            for c in range(w):
                x = px
                y = py
                if kind:
                    kx = jx
                    ky = jy
                else:
                    kx = px
                    ky = py
                n = 0
                while n < iters:
                    if x > lim or x < 0 - lim or y > lim or y < 0 - lim:
                        break
                    xx = (x * x) >> 14
                    yy = (y * y) >> 14
                    if xx + yy > four:
                        break
                    y = ((x * y) >> 13) + ky
                    x = xx - yy + kx
                    n += 1
                if n >= iters:
                    v = 0
                else:
                    v = 1 + n % 15
                if i & 1:
                    buf[i >> 1] = buf[i >> 1] | (v << 4)
                else:
                    buf[i >> 1] = v
                i += 1
                px += step
            py += step
        return i

    VIPER = True
except Exception:            # no viper (a PC, or a firmware built without it)
    VIPER = False

    def _rows(out, kind, x0, y0, step, w, h, iters, jx, jy):
        lim, four = 2 << FRAC, 4 << FRAC
        i = 0
        py = y0
        for r in range(h):
            px = x0
            for c in range(w):
                x, y = px, py
                kx, ky = (jx, jy) if kind else (px, py)
                n = 0
                while n < iters:
                    if x > lim or x < -lim or y > lim or y < -lim:
                        break
                    xx, yy = (x * x) >> FRAC, (y * y) >> FRAC
                    if xx + yy > four:
                        break
                    y = ((x * y) >> (FRAC - 1)) + ky
                    x = xx - yy + kx
                    n += 1
                v = 0 if n >= iters else 1 + n % 15
                if i & 1:
                    out[i >> 1] |= v << 4
                else:
                    out[i >> 1] = v
                i += 1
                px += step
            py += step
        return i


def rows(out, kind, x0, y0, step, w, h, iters, jx=0, jy=0):
    return _rows(out, kind, x0, y0, step, w, h, iters, jx, jy)


def run(args):
    """The script's entry (Brain Slug RUN): args as in the header. w * h must be even;
    the reply is w * h // 2 bytes in base64, so keep w * h <= 4096."""
    if args[:1] == ["INFO"]:
        return "OK viper %d frac %d mhz %d loaded %d" % (VIPER, FRAC, freq_mhz(), LOADED_AT)
    if args[:1] == ["FREQ"]:
        if len(args) != 2 or args[1] not in ("80", "160", "240"):
            return "ERR FREQ 80, 160 or 240"
        was = freq_mhz()
        try:
            machine.freq(int(args[1]) * 1000000)
        except Exception as e:
            return "ERR %s" % e
        return "OK %d" % was
    try:
        v = [int(p) for p in args]
    except ValueError:
        return "ERR number"
    if len(v) not in (7, 9):
        return "ERR args"
    kind, x0, y0, step, w, h, iters = v[:7]
    jx, jy = v[7:9] if len(v) == 9 else (0, 0)
    if w <= 0 or h <= 0 or (w * h) & 1 or w * h > 4096 or not 0 < iters <= 1000:
        return "ERR size"
    out = bytearray(w * h // 2)
    rows(out, kind, x0, y0, step, w, h, iters, jx, jy)
    return "OK " + ubinascii.b2a_base64(out).decode().strip()
