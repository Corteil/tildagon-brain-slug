# The Brain Slug badge app's title picture: a square around the slug in Brian's
# picture (art/brain_slug_source.jpg), background made pure black (only the green glow
# kept) so it sits on the round black screen without a visible square, then all in
# the app's green.
#   python3 tools/make_title_image.py [size]   -> tildagon_app/slug_title.jpg
import sys
from PIL import Image

size = int(sys.argv[1]) if len(sys.argv) > 1 else 150
im = Image.open("art/brain_slug_source.jpg").convert("RGB")
W, H = im.size
side = int(H * 0.92)
cx, cy = int(W * 0.504), int(H * 0.49)
im = im.crop((cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2))
px = im.load()
for y in range(im.height):
    for x in range(im.width):
        r, g, b = px[x, y]
        glow = g - max(r, b)             # how much greener than anything else
        if glow < 25 or g < 50:
            px[x, y] = (0, 0, 0)
        elif glow < 60:                  # soft edge
            k = (glow - 25) / 35
            px[x, y] = (int(r * k), int(g * k), int(b * k))
# All one green (the app's GREEN, 0.2 0.95 0.4): each pixel keeps its brightness, the
# brightest becomes full GREEN (the picture's lines glow nearly white in the middle)
GREEN = (51, 242, 102)
peak = max(max(px[x, y]) for y in range(im.height) for x in range(im.width)) or 1
for y in range(im.height):
    for x in range(im.width):
        v = max(px[x, y]) / peak
        px[x, y] = tuple(int(c * v) for c in GREEN)
im = im.resize((size, size), Image.LANCZOS)
im.save("tildagon_app/slug_title.jpg", quality=90)
print("tildagon_app/slug_title.jpg", im.size)
