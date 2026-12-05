# Render the Brain Slug screen art to a PNG on a PC: python3 tools/preview_slug.py out.png
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "badge2022", "brain_slug"))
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


g = Gfx()
art.draw_icons(g, True, True, True, False)
art.draw_slug(g)
g.im.resize((art.W * 3, art.H * 3), Image.NEAREST).save(sys.argv[1] if len(sys.argv) > 1 else "slug.png")

# Text as the app shows it (PIL's default font stands in for the TiDAL's 8x8 font).
big = g.im.copy()
dd = ImageDraw.Draw(big)
for i, t in enumerate(("USB 128", "WIFI 42", "", "BrainSlug-4DB1", "pw brainslug", "ADD 2 3 OK 5")):
    dd.text((0, 40 + 10 * i), t, fill=(0, 255, 0))
big.resize((art.W * 3, art.H * 3), Image.NEAREST).save((sys.argv[1] if len(sys.argv) > 1 else "slug.png").replace(".png", "_text.png"))
