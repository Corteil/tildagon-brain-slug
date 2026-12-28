# Mandelbrot / Julia / Koch / Sierpinski / Cantor rows in fixed point, for the Brain Slug fractal demo. The same file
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
# Kinds 2-4 are shapes (iters unused, their depth follows the cell size): 0 = background,
#   KOCH        snowflake; colour = the level whose bump holds the cell, a glow outside
#   SIERPINSKI  triangle; holes coloured by size (Pascal's triangle mod 2: a carry)
#   CANTOR      10 bars, bar k with the middle thirds taken out k times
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
MANDEL, JULIA, KOCH, SIERPINSKI, CANTOR = 0, 1, 2, 3, 4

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


# The shapes, written once: compiled as viper when there is viper, as Python otherwise.
# Units: picture coordinates are 1/16384; Koch works in "side" units (65536 = one side of
# the snowflake's triangle, side 2.0), so 0.866 = 14189/16384, sqrt 3 = 28378/16384.
SHAPES = """
@VIPER
def _shapes(out, kind: int, x0: int, y0: int, step: int, w: int, h: int) -> int:
    buf = ptr8(out)
    keep = 1
    while keep < step:
        keep <<= 1
    keep = 0 - keep                   # bits finer than a cell dropped (no speckle)
    i = 0
    py = y0
    for r in range(h):
        px = x0
        for c in range(w):
            v = 0
            if px > 0 - 40960 and px < 40960 and py > 0 - 40960 and py < 40960:
                if kind == 3:         # Sierpinski: apex (0, -1), base y = 1, side 2.31
                    dy = py + 16384   # a + b, in 1/32768 of the height
                    x3 = (px * 28378) >> 14
                    a = ((dy - x3) >> 1) & keep
                    b = ((dy + x3) >> 1) & keep
                    if dy - x3 >= 0 and dy + x3 >= 0 and dy < 32768:
                        cy = ((a + b) ^ a ^ b) & keep     # where adding a + b carries
                        if cy != 0:
                            k = 14
                            while ((cy >> k) & 1) == 0:
                                k -= 1
                            k = 14 - k                    # 0: the middle hole
                            if k > 7:
                                k = 7
                            v = 1 + k
                        else:
                            v = 12
                elif kind == 2:       # Koch snowflake: triangle side 2.0 round (0, 0)
                    X = px * 2
                    Y = py * 2
                    s = (X * 14189) >> 14
                    d1 = s - (Y >> 1)
                    d2 = 0 - s - (Y >> 1)
                    if Y >= d1 and Y >= d2:           # turn the nearest side to the bottom
                        lx = X
                        ly = Y
                    elif d1 >= d2:
                        lx = 0 - (X >> 1) - ((Y * 14189) >> 14)
                        ly = s - (Y >> 1)
                    else:
                        lx = ((Y * 14189) >> 14) - (X >> 1)
                        ly = 0 - s - (Y >> 1)
                    if ly < 18918:                    # inside the triangle
                        v = 6
                    else:
                        x = lx + 32768                # along the side, 0..65536
                        y = ly - 18918                # out from it
                        cs = step * 2
                        k = 1
                        while k < 13 and cs < 5461:
                            if y <= 0 or y > 40000:
                                break
                            t = (y * 28378) >> 14
                            if t >= x or t >= 65536 - x:
                                break                 # beyond this side's bumps
                            if x > 21845 and x < 43691:
                                if x < 32768:
                                    t = ((x - 21845) * 28378) >> 14
                                else:
                                    t = ((43691 - x) * 28378) >> 14
                                if y < t:             # in this level's bump
                                    v = 6 + k
                                    if v > 15:
                                        v = 15
                                    break
                            if x <= 21845:
                                x = x * 3
                                y = y * 3
                            elif x >= 43691:
                                x = (x - 43691) * 3
                                y = y * 3
                            elif x < 32768:           # the bump's left side, turned flat
                                dx = x - 21845
                                x = 3 * ((dx >> 1) + ((y * 14189) >> 14))
                                y = 3 * ((y >> 1) - ((dx * 14189) >> 14))
                            else:                     # its right side
                                dx = x - 32768
                                dy = y - 18918
                                x = 3 * ((dx >> 1) - ((dy * 14189) >> 14))
                                y = 3 * (((dx * 14189) >> 14) + (dy >> 1))
                            cs = cs * 3
                            k += 1
                        if v == 0 and k > 2:          # just outside: a glow
                            v = k - 2
                            if v > 3:
                                v = 3
                else:                 # Cantor: 10 bars from y = -1, x -1.2..1.2
                    t = py + 16384
                    if t >= 0:
                        k = t // 3277
                        u = px + 19683
                        if k < 10 and t - k * 3277 < 2130 and u >= 0 and u < 39366:
                            size = 39366      # 2 * 3**9: thirds exact to bar 9
                            j = 0
                            v = 4 + k
                            while j < k and size // 3 >= step:
                                u = u * 3
                                d = u // 39366
                                u = u - d * 39366
                                if d == 1:
                                    v = 0
                                    break
                                size = size // 3
                                j += 1
            if i & 1:
                buf[i >> 1] = buf[i >> 1] | (v << 4)
            else:
                buf[i >> 1] = v
            i += 1
            px += step
        py += step
    return i
"""
if VIPER:
    exec(SHAPES.replace("@VIPER", "@micropython.viper"))
else:
    def ptr8(b):
        return b
    exec(SHAPES.replace("@VIPER", ""))


def rows(out, kind, x0, y0, step, w, h, iters, jx=0, jy=0):
    if kind >= KOCH:
        return _shapes(out, kind, x0, y0, step, w, h)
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
