# Render the Brain Slug screen to a PNG on a PC: python3 tools/preview_slug.py out.png
import sys, os
here = os.path.join(os.path.dirname(__file__), "..", "badge2022", "brain_slug")
sys.path.insert(0, here)
from PIL import Image, ImageDraw
import slug_art as art


def colour(c):
    return (((c >> 11) & 31) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31)


class Gfx:
    def __init__(self):
        self.im = Image.new("RGB", (art.W, art.H))
        self.d = ImageDraw.Draw(self.im)

    def line(self, x0, y0, x1, y1, c):
        self.d.line((x0, y0, x1, y1), fill=colour(c))

    def fill_rect(self, x, y, w, h, c):
        if w > 0 and h > 0:
            self.d.rectangle((x, y, x + w - 1, y + h - 1), fill=colour(c))

    def blit_buffer(self, buf, x, y, w, h):
        for i in range(w * h):
            self.im.putpixel((x + i % w, y + i // w), colour(buf[2 * i] << 8 | buf[2 * i + 1]))

    def text(self, s, x, y):   # PIL's default font stands in for the TiDAL's 8x8 font
        self.d.text((x, y - 1), s, fill=(0, 255, 0))


g = Gfx()
if art.draw_image(g, os.path.join(here, "slug.bin")) is None:
    art.draw_slug(g)
art.draw_icons(g, True, True, True, False)
for y, t in ((4, "BrainSlug"), (14, "-4DB1"), (24, "brainslug")):
    g.text(t, 28, y)
g.text("USB 128 WIFI 42", 0, 36)
g.im.resize((art.W * 3, art.H * 3), Image.NEAREST).save(sys.argv[1] if len(sys.argv) > 1 else "slug.png")
