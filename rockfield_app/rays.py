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
DIRS = array("h", bytes(N * N * 3 * 2))        # (no 76 KB list on the way)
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
SCR = array("i", [0] * 4)                 # _march -> _shade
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
# Small functions on purpose, each loop body short: MicroPython 1.18's viper (the
# TiDAL) got one big function wrong (loops that quit after a row, then a crash), and a
# sum of products of array reads wrong; so array values go into locals before sums.
# SCR passes the hit's direction in the rock's frame from _march to _shade.

@VIPER
def _march(b: int, k: int, t: int, tend: int) -> int:
    vis = ptr32(VIS)
    dirs = ptr16(DIRS)
    sn = ptr8(SINT)
    wv = ptr32(WAVES)
    km = ptr32(KM)
    scr = ptr32(SCR)
    d0 = dirs[k]
    d1 = dirs[k + 1]
    d2 = dirs[k + 2]
    if d0 > 32767:
        d0 -= 65536
    if d1 > 32767:
        d1 -= 65536
    cx = vis[b]
    cy = vis[b + 1]
    cz = vis[b + 2]
    R = vis[b + 3]
    cls = vis[b + 10]
    seed = vis[b + 11]
    kb = cls * 9
    k0 = km[kb]
    k1 = km[kb + 1]
    k2 = km[kb + 2]
    k3 = km[kb + 3]
    k4 = km[kb + 4]
    k5 = km[kb + 5]
    k6 = km[kb + 6]
    k7 = km[kb + 7]
    k8 = km[kb + 8]
    wb = cls * 15
    ax = wv[wb]
    ay = wv[wb + 1]
    az = wv[wb + 2]
    aa = wv[wb + 3]
    ap = wv[wb + 4] + seed
    bx = wv[wb + 5]
    by = wv[wb + 6]
    bz = wv[wb + 7]
    ba = wv[wb + 8]
    bp = wv[wb + 9] + seed
    ex = wv[wb + 10]
    ey = wv[wb + 11]
    ez = wv[wb + 12]
    ea = wv[wb + 13]
    ep = wv[wb + 14] + seed
    dist = R
    steps = 0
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
        l0 = (k0 * u0 + k3 * u1 + k6 * u2) >> 14
        l1 = (k1 * u0 + k4 * u1 + k7 * u2) >> 14
        l2 = (k2 * u0 + k5 * u1 + k8 * u2) >> 14
        sa = sn[(((l0 * ax + l1 * ay + l2 * az) >> 14) + ap) & 255]
        sb = sn[(((l0 * bx + l1 * by + l2 * bz) >> 14) + bp) & 255]
        se = sn[(((l0 * ex + l1 * ey + l2 * ez) >> 14) + ep) & 255]
        sdf = dist - R - ((R * (aa * (sa - 128) + ba * (sb - 128) + ea * (se - 128))) >> 10)
        if sdf < 3:
            scr[0] = l0
            scr[1] = l1
            scr[2] = l2
            return t
        if sdf > 4:
            t += (sdf * 3) >> 2
        else:
            t += 3
        steps += 1
    return 0

@VIPER
def _shade(b: int, t: int) -> int:
    vis = ptr32(VIS)
    sn = ptr8(SINT)
    wv = ptr32(WAVES)
    scr = ptr32(SCR)
    l0 = scr[0]
    l1 = scr[1]
    l2 = scr[2]
    cls = vis[b + 10]
    seed = vis[b + 11]
    wb = cls * 15
    ax = wv[wb]
    ay = wv[wb + 1]
    az = wv[wb + 2]
    aa = wv[wb + 3]
    ap = wv[wb + 4] + seed
    bx = wv[wb + 5]
    by = wv[wb + 6]
    bz = wv[wb + 7]
    ba = wv[wb + 8]
    bp = wv[wb + 9] + seed
    ex = wv[wb + 10]
    ey = wv[wb + 11]
    ez = wv[wb + 12]
    ea = wv[wb + 13]
    ep = wv[wb + 14] + seed
    # the waves' slope tilts the surface
    ca = sn[(((l0 * ax + l1 * ay + l2 * az) >> 14) + ap + 64) & 255]
    cb = sn[(((l0 * bx + l1 * by + l2 * bz) >> 14) + bp + 64) & 255]
    ce = sn[(((l0 * ex + l1 * ey + l2 * ez) >> 14) + ep + 64) & 255]
    ga = aa * (ca - 128)
    gb = ba * (cb - 128)
    ge = ea * (ce - 128)
    g0 = ga * ax + gb * bx + ge * ex
    g1 = ga * ay + gb * by + ge * ey
    g2 = ga * az + gb * bz + ge * ez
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
    lx = vis[b + 12]
    ly = vis[b + 13]
    lz = vis[b + 14]
    lam = (n0 * lx + n1 * ly + n2 * lz) // nl
    if lam < 0:
        lam = 0
    light = 2400 + ((lam * 13) >> 4)          # ambient + diffuse, 16384 = 1
    if t >= 4000:
        return 2
    light = light * (4000 - t) // 4000        # fog
    sh = 2 + ((light * 14) >> 14)
    if sh > 15:
        sh = 15
    return sh

@VIPER
def _render(out, r0: int, r1: int, nvis: int) -> int:
    o = ptr8(out)
    vis = ptr32(VIS)
    dirs = ptr16(DIRS)
    cw = ptr32(CAMW)
    c0 = cw[0]
    c1 = cw[1]
    c2 = cw[2]
    c3 = cw[3]
    c4 = cw[4]
    c5 = cw[5]
    c6 = cw[6]
    c7 = cw[7]
    c8 = cw[8]
    i = 0
    r = r0
    while r < r1:
        col = 0
        while col < 80:
            k = (r * 80 + col) * 3
            d0 = dirs[k]
            d1 = dirs[k + 1]
            d2 = dirs[k + 2]
            if d0 > 32767:
                d0 -= 65536
            if d1 > 32767:
                d1 -= 65536
            best = 1 << 29                # (1 << 30 is past viper's small ints)
            shade = 0
            v = 0
            while v < nvis:
                b = v * 16
                v += 1
                bx0 = vis[b + 6]
                bx1 = vis[b + 7]
                by0 = vis[b + 8]
                by1 = vis[b + 9]
                if col < bx0 or col > bx1 or r < by0 or r > by1:
                    continue
                cx = vis[b]
                cy = vis[b + 1]
                cz = vis[b + 2]
                cc = vis[b + 5]
                bb = (d0 * cx + d1 * cy + d2 * cz) >> 14
                disc = bb * bb - cc
                if disc < 0:
                    continue
                s = 0                     # square root of disc, bit by bit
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
                hit = int(_march(b, k, t, tend))
                if hit:
                    best = hit
                    shade = int(_shade(b, hit))
            if shade == 0:                # sky: a star where the world says so
                w0 = (c0 * d0 + c3 * d1 + c6 * d2) >> 22
                w1 = (c1 * d0 + c4 * d1 + c7 * d2) >> 22
                w2 = (c2 * d0 + c5 * d1 + c8 * d2) >> 22
                key = (w0 + 64) + ((w1 + 64) << 7) + ((w2 + 64) << 14)
                # mixed well (a plain multiply put the stars in lines and arcs); every
                # product stays under 2**31, so viper and plain Python agree
                h = ((key ^ (key >> 9)) * 997) & 1048575
                h = ((h ^ (h >> 10)) * 991) & 1048575
                h = h ^ (h >> 8)
                if (h & 511) == 0:
                    shade = 1
            if i & 1:
                lo = o[i >> 1]
                o[i >> 1] = lo | (shade << 4)
            else:
                o[i >> 1] = shade
            i += 1
            col += 1
        r += 1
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
