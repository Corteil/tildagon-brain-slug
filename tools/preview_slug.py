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

    def text(self, font, s, x, y, fg=art.GREEN, bg=art.BLACK):
        # PIL's default font stands in for the TiDAL's 8x8 font
        self.d.rectangle((x, y, x + 8 * len(s) - 1, y + 7), fill=colour(bg))
        self.d.text((x, y - 2), s, fill=colour(fg))


g = Gfx()
if art.draw_image(g, os.path.join(here, "slug.bin")) is None:
    art.draw_slug(g)
out = sys.argv[1] if len(sys.argv) > 1 else "slug.png"
art.draw_icons(g, None, True, True, True, False)
g.text(None, "4DB1", (art.W - 32) // 2, 2)
g.text(None, "USB 128 WIFI 42", 0, 20)
g.text(None, "ADD 2 3 OK 5", 0, 32)
g.im.resize((art.W * 3, art.H * 3), Image.NEAREST).save(out)
# The pairing prompt (only with the TiDAL's "brain_slug_pairing" setting on).
g.text(None, "%-16s" % "PAIR 7C4F?", 0, 20, art.BLACK, art.GREEN)
g.text(None, "%-16s" % "PRESS JOYSTICK", 0, 32)
g.im.resize((art.W * 3, art.H * 3), Image.NEAREST).save(out.replace(".png", "_pair.png"))
