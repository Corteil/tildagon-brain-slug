# Turn a picture of green line art on a dark background into badge2022/brain_slug/slug.bin
# for the TiDAL's Brain Slug screen: crops to the green, drops the background (stars,
# nebula), scales it to fit, and stores it as RGB565 big-endian with a 4-byte header
# (width, height, little-endian 16-bit). Its bottom goes to the screen's bottom: the
# TiDAL's USB-C end, towards the badge.
#   python3 tools/make_slug_image.py art/brain_slug_source.jpg [max_w max_h]
import sys, os, struct
import numpy as np
from PIL import Image

src = sys.argv[1]
max_w = int(sys.argv[2]) if len(sys.argv) > 2 else 135
max_h = int(sys.argv[3]) if len(sys.argv) > 3 else 192
out = os.path.join(os.path.dirname(__file__), "..", "badge2022", "brain_slug", "slug.bin")

im = Image.open(src).convert("RGB")
a = np.asarray(im).astype(float)
glow = a[..., 1] - (a[..., 0] + a[..., 2]) / 2          # how much greener than grey
ys, xs = np.nonzero(glow > 60)
pad = 12
box = (max(xs.min() - pad, 0), max(ys.min() - pad, 0),
       min(xs.max() + pad, im.width), min(ys.max() + pad, im.height))
im = im.crop(box)
scale = min(max_w / im.width, max_h / im.height)
im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)

a = np.asarray(im).astype(float)
glow = a[..., 1] - (a[..., 0] + a[..., 2]) / 2
keep = np.clip((glow - 15) / 50, 0, 1)[..., None]       # soft edge keeps the glow
a = (a * keep).clip(0, 255).astype(np.uint16)
rgb565 = ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)
with open(out, "wb") as f:
    f.write(struct.pack("<HH", im.width, im.height))
    f.write(rgb565.astype(">u2").tobytes())
print("%s: %d x %d, %d bytes" % (os.path.normpath(out), im.width, im.height, os.path.getsize(out)))
