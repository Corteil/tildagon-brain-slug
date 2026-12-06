# Ray-marched rock field for the Brain Slug rock field demo. The same file is a module of
# the badge app (Tildagon, MicroPython 1.28) and a Brain Slug script on the TiDAL (1.18):
#   RUN rays FRAME r0 r1 tms x y z c0..c8 count seed  ->  OK <base64 of rows r0..r1>
#   RUN rays INFO                                     ->  OK viper 1 mhz 160 ...
#   RUN rays FREQ <mhz>                               ->  OK <the MHz it was>
#
# The scene: COUNT rocks in a cube SIDE wide that wraps round the camera, made from the
# seed (the same on both sides). Each rock is a sphere with three waves on it (lumps),
# turning with one of SPINS tumbling classes. Each picture cell's ray is tested against
# the rocks in view (nearest first), then marched to the lumpy surface; the light comes
# from the waves' slope, with fog by distance. Background: stars fixed in the world.
#
#   set_frame(cam, x, y, z, tms)   the view (both sides, from the same numbers)
#   render(out, r0, r1)            rows r0..r1 into out: a 4-bit shade per cell, two
#                                  a byte (low nibble first): 0 sky, 1 star, 2-15 rock
import math, time
try:
    import ubinascii
except ImportError:
    import binascii as ubinascii
try:
    import machine
except ImportError:
    machine = None
from array import array

N = 80                   # cells across and down (3 px each on the badge)
FC = 50                  # focal length in cells (150 px: about 77 degrees across)
SIDE = 8192              # the field cube, wraps
SPINS = 8
FAR = 4000
NEAR = 40
SIZES = (90, 150, 240, 360)     # rock radius by size
VIS_INTS = 16
MAX_VIS = 48
LOADED_AT = time.ticks_ms() if hasattr(time, "ticks_ms") else 0

# a direction per cell (camera space, 16384 = 1), worked out once
DIRS = array("h", [0] * (N * N * 3))
for _r in range(N):
    for _c in range(N):
        _x, _y = _c - N / 2 + 0.5, _r - N / 2 + 0.5
        _l = math.sqrt(_x * _x + _y * _y + FC * FC)
        _k = (_r * N + _c) * 3
        DIRS[_k], DIRS[_k + 1], DIRS[_k + 2] = int(_x / _l * 16384), int(_y / _l * 16384), int(FC / _l * 16384)
SINT = bytearray(int(128 + 127 * math.sin(i * 2 * math.pi / 256)) for i in range(256))

# per class: three waves (kx, ky, kz, amplitude, phase); |k| = 128 x cycles
WAVES = array("i", [0] * (SPINS * 15))
_s = 12345
for _c in range(SPINS):
    for _w, (_cyc, _amp) in enumerate(((1.0, 2), (2.0, 1), (3.5, 1))):
        _v = []
        for _ in range(3):
            _s = (_s * 1103515245 + 12345) & 0x7FFFFFFF
            _v.append(((_s >> 8) & 1023) / 511.5 - 1)
        _l = math.sqrt(sum(a * a for a in _v)) or 1
        _b = _c * 15 + _w * 5
        for _i in range(3):
            WAVES[_b + _i] = int(_v[_i] / _l * 128 * _cyc)
        _s = (_s * 1103515245 + 12345) & 0x7FFFFFFF
        WAVES[_b + 3], WAVES[_b + 4] = _amp, (_s >> 8) & 255

KM = array("i", [0] * (SPINS * 9))       # camera x spin per class
CAMW = array("i", [0] * 9)                # the camera rows (for the stars)
VIS = array("i", [0] * (MAX_VIS * VIS_INTS))
LIGHT = (-0.45, -0.55, -0.70)             # towards the light: up, left, behind the camera
POS = array("h")
KIND = bytearray()
FIELD = [None]                            # (seed, count) the field was made from
NVIS = [0]


def freq_mhz():
    try:
        return machine.freq() // 1000000
    except Exception:
        return 0


def make_field(seed, count):
    global POS, KIND
    if FIELD[0] == (seed, count):
        return
    s = seed & 0x7FFFFFFF or 1
    pos = array("h", [0] * (count * 3))
    kind = bytearray(count)
    for i in range(count):
        for k in range(3):
            s = (s * 1103515245 + 12345) & 0x7FFFFFFF
            pos[i * 3 + k] = (s >> 8) % SIDE
        s = (s * 1103515245 + 12345) & 0x7FFFFFFF
        r = (s >> 8) & 255
        size = 0 if r < 110 else 1 if r < 190 else 2 if r < 235 else 3
        kind[i] = ((s >> 16) & 7) | (size << 3)
    POS, KIND = pos, kind
    FIELD[0] = (seed, count)


def spin_axis(c):
    a = 2.39996 * c
    z = 1 - 2 * (c + 0.5) / SPINS
    r = math.sqrt(1 - z * z)
    return (r * math.cos(a), r * math.sin(a), z), 0.3 + 0.2 * c


def set_frame(cam, x, y, z, tms):
    """cam: the camera's rows (right, down, forward) as 9 integers (16384 = 1); x, y, z
    its place in the field; tms: milliseconds (the rocks' tumble). Fills VIS, nearest
    first, and returns how many rocks are in view."""
    t = tms / 1000
    for i in range(9):
        CAMW[i] = cam[i]
    ll = []
    for c in range(SPINS):
        (ax, ay, az), rate = spin_axis(c)
        a = rate * t
        co, si = math.cos(a), math.sin(a)
        k = 1 - co
        m = (co + ax * ax * k, ax * ay * k - az * si, ax * az * k + ay * si,
             ay * ax * k + az * si, co + ay * ay * k, ay * az * k - ax * si,
             az * ax * k - ay * si, az * ay * k + ax * si, co + az * az * k)
        for r in range(3):
            c0, c1, c2 = cam[r * 3], cam[r * 3 + 1], cam[r * 3 + 2]
            for col in range(3):
                KM[c * 9 + r * 3 + col] = int(c0 * m[col] + c1 * m[3 + col] + c2 * m[6 + col])
        # the light in the rock's own frame (K transposed), 16384 = 1
        ll.append(tuple(int((KM[c * 9 + col] * LIGHT[0] + KM[c * 9 + 3 + col] * LIGHT[1] +
                             KM[c * 9 + 6 + col] * LIGHT[2])) for col in range(3)))
    found = []
    for i in range(len(KIND)):
        dx = ((POS[i * 3] - x + 4096) & 8191) - 4096
        dy = ((POS[i * 3 + 1] - y + 4096) & 8191) - 4096
        dz = ((POS[i * 3 + 2] - z + 4096) & 8191) - 4096
        cz = (cam[6] * dx + cam[7] * dy + cam[8] * dz) >> 14
        kd = KIND[i]
        R = SIZES[(kd >> 3) & 3]
        rb = R * 3 // 2 + 4
        if cz < NEAR + rb or cz > FAR + rb:
            continue
        cx = (cam[0] * dx + cam[1] * dy + cam[2] * dz) >> 14
        cy = (cam[3] * dx + cam[4] * dy + cam[5] * dz) >> 14
        sx, sy = cx * FC // cz + N // 2, cy * FC // cz + N // 2
        rs = rb * FC // cz + 2
        if sx + rs < 0 or sx - rs >= N or sy + rs < 0 or sy - rs >= N:
            continue
        found.append((cz, cx, cy, R, rb, max(0, sx - rs), min(N - 1, sx + rs),
                      max(0, sy - rs), min(N - 1, sy + rs), kd & 7, (i * 37) & 255))
    found.sort()
    n = min(len(found), MAX_VIS)
    for v in range(n):
        cz, cx, cy, R, rb, x0, x1, y0, y1, c, seed = found[v]
        b = v * VIS_INTS
        lx, ly, lz = ll[c]
        VIS[b:b + 15] = array("i", (cx, cy, cz, R, rb * rb, cx * cx + cy * cy + cz * cz - rb * rb,
                                    x0, x1, y0, y1, c, seed, lx, ly, lz))
    NVIS[0] = n
    return n


SRC = """
@VIPER
def _render(out, r0: int, r1: int, nvis: int) -> int:
    o = ptr8(out)
    vis = ptr32(VIS)
    dirs = ptr16(DIRS)
    sn = ptr8(SINT)
    wv = ptr32(WAVES)
    km = ptr32(KM)
    cw = ptr32(CAMW)
    i = 0
    for r in range(r0, r1):
        for col in range(80):
            k = (r * 80 + col) * 3
            d0 = dirs[k]
            d1 = dirs[k + 1]
            d2 = dirs[k + 2]
            if d0 > 32767:                    # ptr16 reads unsigned
                d0 -= 65536
            if d1 > 32767:
                d1 -= 65536
            best = 1 << 29                # (1 << 30 is past viper's small ints)
            shade = 0
            v = 0
            while v < nvis:
                b = v * 16
                v += 1
                if col < vis[b + 6] or col > vis[b + 7] or r < vis[b + 8] or r > vis[b + 9]:
                    continue
                cx = vis[b]
                cy = vis[b + 1]
                cz = vis[b + 2]
                bb = (d0 * cx + d1 * cy + d2 * cz) >> 14
                disc = bb * bb - vis[b + 5]
                if disc < 0:
                    continue
                s = 0                         # square root of disc, bit by bit
                bit = 1 << 28
                while bit > disc:
                    bit >>= 2
                while bit:
                    if disc >= s + bit:
                        disc -= s + bit
                        s = (s >> 1) + bit
                    else:
                        s >>= 1
                    bit >>= 2
                t = bb - s
                if t >= best:
                    continue
                tend = bb + s
                if tend > best:
                    tend = best
                if t < 40:
                    t = 40
                R = vis[b + 3]
                kb = vis[b + 10] * 9
                wb = vis[b + 10] * 15
                seed = vis[b + 11]
                dist = R
                hit = 0
                steps = 0
                l0 = 0
                l1 = 0
                l2 = 0
                while t < tend and steps < 32:
                    q0 = ((d0 * t) >> 14) - cx
                    q1 = ((d1 * t) >> 14) - cy
                    q2 = ((d2 * t) >> 14) - cz
                    n2 = q0 * q0 + q1 * q1 + q2 * q2
                    if dist < 1:
                        dist = 1
                    dist = (dist + n2 // dist) >> 1
                    dist = (dist + n2 // dist) >> 1
                    dist = (dist + n2 // dist) >> 1
                    if dist < 1:
                        dist = 1
                    u0 = (q0 << 14) // dist
                    u1 = (q1 << 14) // dist
                    u2 = (q2 << 14) // dist
                    l0 = (km[kb] * u0 + km[kb + 3] * u1 + km[kb + 6] * u2) >> 14
                    l1 = (km[kb + 1] * u0 + km[kb + 4] * u1 + km[kb + 7] * u2) >> 14
                    l2 = (km[kb + 2] * u0 + km[kb + 5] * u1 + km[kb + 8] * u2) >> 14
                    bump = 0
                    w = 0
                    while w < 3:
                        x = wb + w * 5
                        idx = ((l0 * wv[x] + l1 * wv[x + 1] + l2 * wv[x + 2]) >> 14) + wv[x + 4] + seed
                        bump += wv[x + 3] * (int(sn[idx & 255]) - 128)
                        w += 1
                    sdf = dist - R - ((R * bump) >> 10)
                    if sdf < 3:
                        hit = 1
                        break
                    if sdf > 4:
                        t += (sdf * 3) >> 2
                    else:
                        t += 3
                    steps += 1
                if hit:
                    best = t
                    g0 = 0
                    g1 = 0
                    g2 = 0
                    w = 0
                    while w < 3:                  # the waves' slope: the surface's tilt
                        x = wb + w * 5
                        idx = ((l0 * wv[x] + l1 * wv[x + 1] + l2 * wv[x + 2]) >> 14) + wv[x + 4] + seed
                        cs = wv[x + 3] * (int(sn[(idx + 64) & 255]) - 128)
                        g0 += cs * wv[x]
                        g1 += cs * wv[x + 1]
                        g2 += cs * wv[x + 2]
                        w += 1
                    n0 = (l0 - ((g0 * 402) >> 10)) >> 2
                    n1 = (l1 - ((g1 * 402) >> 10)) >> 2
                    n2 = (l2 - ((g2 * 402) >> 10)) >> 2
                    nn = n0 * n0 + n1 * n1 + n2 * n2
                    nl = 4096
                    nl = (nl + nn // nl) >> 1
                    nl = (nl + nn // nl) >> 1
                    nl = (nl + nn // nl) >> 1
                    nl = (nl + nn // nl) >> 1
                    if nl < 1:
                        nl = 1
                    lam = (n0 * vis[b + 12] + n1 * vis[b + 13] + n2 * vis[b + 14]) // nl
                    if lam < 0:
                        lam = 0
                    light = 2400 + ((lam * 13) >> 4)          # ambient + diffuse, 16384 = 1
                    if t < 4000:
                        light = light * (4000 - t) // 4000    # fog
                    else:
                        light = 0
                    shade = 2 + ((light * 14) >> 14)
                    if shade > 15:
                        shade = 15
            if shade == 0:                        # sky: a star where the world says so
                w0 = (cw[0] * d0 + cw[3] * d1 + cw[6] * d2) >> 22
                w1 = (cw[1] * d0 + cw[4] * d1 + cw[7] * d2) >> 22
                w2 = (cw[2] * d0 + cw[5] * d1 + cw[8] * d2) >> 22
                key = (w0 + 64) + ((w1 + 64) << 7) + ((w2 + 64) << 14)
                h = (key * 997) ^ (key >> 5)
                if (h & 511) == 0:
                    shade = 1
            if i & 1:
                o[i >> 1] = o[i >> 1] | (shade << 4)
            else:
                o[i >> 1] = shade
            i += 1
    return i
"""
try:
    import micropython       # (micropython.viper exists only as a decorator)
    exec(SRC.replace("@VIPER", "@micropython.viper"))
    VIPER = True
except Exception as e:       # a PC, or a firmware without viper
    VIPER = False
    if not isinstance(e, ImportError):
        print("rays: no viper:", e)

    def ptr8(b):
        return b

    def ptr16(a):            # viper's ptr16 reads unsigned: as here
        class U:
            def __getitem__(self, i):
                return a[i] & 0xFFFF
        return U()

    def ptr32(a):
        return a
    exec(SRC.replace("@VIPER", ""))


def render(out, r0, r1):
    return _render(out, r0, r1, NVIS[0])


_OUT = None
_CAM = array("i", [0] * 9)


def run(args):
    """The script's entry (Brain Slug RUN): see the header."""
    global _OUT
    cmd = args[0] if args else ""
    if cmd == "INFO":
        return "OK viper %d mhz %d field %d loaded %d" % (VIPER, freq_mhz(), len(KIND), LOADED_AT)
    if cmd == "FREQ":
        if len(args) != 2 or args[1] not in ("80", "160", "240"):
            return "ERR FREQ 80, 160 or 240"
        was = freq_mhz()
        try:
            machine.freq(int(args[1]) * 1000000)
        except Exception as e:
            return "ERR %s" % e
        return "OK %d" % was
    try:
        v = [int(a) for a in args[1:]]
    except ValueError:
        return "ERR number"
    if cmd == "FRAME" and len(v) == 17:
        r0, r1, tms, x, y, z = v[:6]
        if not 0 <= r0 < r1 <= N or (r1 - r0) * N // 2 > 2100:
            return "ERR rows"
        for j in range(9):
            _CAM[j] = v[6 + j]
        make_field(v[16], v[15])
        set_frame(_CAM, x, y, z, tms)
        if _OUT is None:
            _OUT = bytearray(N * N // 2)
        n = (r1 - r0) * N // 2
        render(_OUT, r0, r1)
        return "OK " + ubinascii.b2a_base64(memoryview(_OUT)[:n]).decode().strip()
    return "ERR FRAME r0 r1 tms x y z c0..c8 count seed, INFO or FREQ"
