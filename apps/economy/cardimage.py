"""The picture of a score card: what a member posts to a feed, a story or a link preview.

Modelled on the card Corey chose (a dark card, the score as the biggest thing on it, a radar of the take's own
dimensions, one line of feedback, one suggested drill, and "Try free on MusicConnectZ" at the foot). It is drawn in
three shapes of the same card:

    card    1200x630   what every link preview (Open Graph / X large card) expects
    square  1080x1080  the mockup itself, for a feed (Instagram, LinkedIn, Facebook, X)
    story   1080x1920  Stories, Reels and TikTok, with the platforms' own UI kept off what matters

EVERY NUMBER ON IT IS A STORED ONE. This module draws a plain dict and decides nothing: the overall, each
dimension's score, the rung a number has earned, the feedback line and the drill all come from `scorecard.facts` over
the take the coach stored, never from a request. There is no placeholder value anywhere in it. A dimension that was
not scored is left off the chart rather than drawn as a zero, and fewer than three real numbers is not a radar, so
the panel falls back to the coach's own words instead of a polygon with nothing behind it.

Why a picture can carry the fix line when it used to carry only numbers: the line says which part is strongest and
which to work on, and the name of the exercise. That is the same first line of "what worked / to fix" the public
page already shows to a stranger. What stays on the page and off the picture is the long form: HookZ and FeelZ tips
with their what / why / how, and the exercise's steps.
"""
import io
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .scorecard import ladder as _server_ladder, plain_label

HERE = Path(__file__).resolve().parent
FONT_DIR = HERE / "fonts"
LOGO_PATH = HERE / "assets" / "logo-256.png"
TILE_DIR = HERE / "assets"             # badge_<rung>.jpg: the RankZ art the app draws, at 256px

WIDE, SQUARE, STORY = "card", "square", "story"
SIZES = {WIDE: (1200, 630), SQUARE: (1080, 1080), STORY: (1080, 1920)}
FORMATS = tuple(SIZES)

# Corey's tagline from the mockup. One line to change or to delete; it is not used anywhere else in the product.
TAGLINE = "PLAY. CONNECT. GROW."
SITE = "musicconnectz.net"

# The house palette (tailwind.config.js) plus the mockup's violet.
BG = (7, 6, 13)
WHITE = (255, 255, 255)
MUTED = (176, 170, 202)
DIM = (128, 121, 158)
VIOLET = (124, 58, 237)
PURPLE = (168, 85, 247)
LAVENDER = (196, 181, 253)
CYAN = (34, 230, 255)
PINK = (255, 43, 209)
EMBER = (255, 85, 0)
GOLD = (255, 207, 63)
EMERALD = (110, 231, 183)

# The same three colours rating.js gives a number, at the same two thresholds: emerald from 8, gold from 5, ember
# below. A 6 is the colour on a picture that it is in every row of the app.
TONE_HIGH, TONE_MID = 8, 5

TIER_COLOR = {"acceptable": (196, 181, 253), "alright": (103, 232, 249), "thorough": (167, 243, 208), "decent": (226, 232, 240),
              "legendary": (253, 224, 71), "supreme": (253, 186, 116), "perfect": (240, 171, 252)}

SS = 2          # every shape is drawn at this multiple and averaged down


def tone(v):
    return EMERALD if v >= TONE_HIGH else GOLD if v >= TONE_MID else EMBER


# ---- text ---------------------------------------------------------------------------------------------------

# What the bundled font can draw. Anything else (an emoji in a model's reply, a script we hold no glyphs for) would
# come out as an empty box on somebody's public picture, so it is dropped before drawing.
_DRAWABLE = re.compile(r"[^ -~ -ſ‐-‧‰-›€™←-↓−•]")
_SPACES = re.compile(r"\s+")


def clean(text, n=None):
    s = _SPACES.sub(" ", _DRAWABLE.sub("", str(text or ""))).strip()
    if n and len(s) > n:
        cut = s[: n - 1]
        s = (cut[: cut.rfind(" ")] if " " in cut else cut).rstrip(",;: ") + "…"
    return s


def plain(label):
    """A dimension's name without its emoji: "Breath 🫁" is "Breath"."""
    return clean(plain_label(label))


_WEIGHTS = {"black": "Inter-ExtraBold.otf", "bold": "Inter-Bold.otf", "semi": "Inter-SemiBold.otf",
            "medium": "Inter-Medium.otf"}
_FALLBACKS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf")


@lru_cache(maxsize=256)
def load_font(weight, px):
    """The bundled Inter at a pixel size, else DejaVu, else Pillow's own: a card must always draw."""
    px = max(1, int(px))
    for path in (str(FONT_DIR / _WEIGHTS.get(weight, _WEIGHTS["bold"])),) + _FALLBACKS:
        try:
            return ImageFont.truetype(path, px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


@lru_cache(maxsize=1)
def _logo():
    try:
        return Image.open(LOGO_PATH).convert("RGBA")
    except OSError:                                          # pragma: no cover - the file ships with the code
        return None


@lru_cache(maxsize=8)
def _tile(key):
    """The RankZ art of one rung, as the app draws it, or None when the file is not there. The key is the server's
    and is cut down to letters anyway: a name is never a path."""
    try:
        return Image.open(TILE_DIR / f"badge_{re.sub('[^a-z_]', '', str(key))}.jpg").convert("RGBA")
    except OSError:
        return None


# ---- colour -------------------------------------------------------------------------------------------------

def _mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _ramp(stops, n):
    out = []
    for i in range(n):
        t = i / (n - 1) if n > 1 else 0.0
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if t <= p1:
                out.append(_mix(c0, c1, 0 if p1 == p0 else max(0.0, (t - p0) / (p1 - p0))))
                break
        else:
            out.append(stops[-1][1])
    return out


def gradient(w, h, stops, vertical=False):
    """An RGB image fading through `stops` [(0..1, rgb)], left to right or top to bottom."""
    w, h = max(1, int(w)), max(1, int(h))
    n = h if vertical else w
    line = Image.new("RGB", (1, n) if vertical else (n, 1))
    line.putdata(_ramp(stops, n))
    return line.resize((w, h), Image.NEAREST)


# ---- the canvas -----------------------------------------------------------------------------------------------

class Art:
    """A canvas that takes design pixels and draws them at SS times the size.

    Text is drawn in opaque colour straight onto it (the glyph edges are anti-aliased by the font engine); anything
    translucent, round or blurred is drawn on its own transparent layer and composited, which is what keeps the
    canvas opaque and the edges clean.
    """

    def __init__(self, w, h, k=SS, base=None):
        self.w, self.h, self.k = w, h, k
        if base is not None:                     # the same soft background every card of this shape starts from
            self.im = base.resize((w * k, h * k), Image.BICUBIC).convert("RGBA")
        else:
            self.im = Image.new("RGBA", (w * k, h * k), BG + (255,))
        self.d = ImageDraw.Draw(self.im)

    # -- measuring
    def font(self, weight, size):
        return load_font(weight, round(size * self.k))

    def width(self, s, weight, size, tracking=0.0):
        if not s:
            return 0.0
        return self.d.textlength(s, font=self.font(weight, size)) / self.k + tracking * (len(s) - 1)

    def fit(self, s, weight, size, max_w, tracking=0.0, floor=0.55):
        """The largest size up to `size` that keeps `s` inside `max_w`, never under floor * size."""
        w = self.width(s, weight, size, tracking)
        return size if w <= max_w else max(size * floor, size * max_w / w)

    # -- text
    def text(self, x, y, s, weight, size, fill, align="l", tracking=0.0, base="s"):
        """`s` with its baseline (or middle, base="m") at y; x is the left, centre or right edge."""
        if not s:
            return 0.0
        f = self.font(weight, size)
        w = self.width(s, weight, size, tracking)
        x0 = x if align == "l" else x - w / 2 if align == "m" else x - w
        if not tracking:
            self.d.text((x0 * self.k, y * self.k), s, font=f, fill=fill + (255,), anchor="l" + base)
        else:
            cx = x0 * self.k
            for ch in s:
                self.d.text((cx, y * self.k), ch, font=f, fill=fill + (255,), anchor="l" + base)
                cx += self.d.textlength(ch, font=f) + tracking * self.k
        return w

    def gradient_text(self, x, y, s, weight, size, stops, align="l", tracking=0.0):
        w = self.width(s, weight, size, tracking)
        x0 = x if align == "l" else x - w / 2 if align == "m" else x - w
        pad = size * 0.4
        box = (x0 - pad, y - size * 1.1, x0 + w + pad, y + size * 0.4)
        bw, bh = round((box[2] - box[0]) * self.k), round((box[3] - box[1]) * self.k)
        mask = Image.new("L", (bw, bh), 0)
        md = ImageDraw.Draw(mask)
        f = self.font(weight, size)
        cx = pad * self.k
        by = (y - box[1]) * self.k
        if tracking:
            for ch in s:
                md.text((cx, by), ch, font=f, fill=255, anchor="ls")
                cx += md.textlength(ch, font=f) + tracking * self.k
        else:
            md.text((cx, by), s, font=f, fill=255, anchor="ls")
        fill = gradient(bw, bh, stops)
        self.im.paste(fill.convert("RGBA"), (round(box[0] * self.k), round(box[1] * self.k)), mask)
        return w

    def glow_text(self, x, y, s, weight, size, color, align="l", radius=14, alpha=150):
        """Soft light behind a word: the same text blurred, under the crisp one drawn after."""
        w = self.width(s, weight, size)
        x0 = x if align == "l" else x - w / 2 if align == "m" else x - w
        pad = radius * 3
        box = (x0 - pad, y - size - pad, x0 + w + pad, y + size * 0.4 + pad)
        bw, bh = round(box[2] - box[0]), round(box[3] - box[1])
        lay = Image.new("RGBA", (bw, bh), color + (0,))
        ImageDraw.Draw(lay).text((pad, y - box[1]), s, font=load_font(weight, round(size)), fill=color + (alpha,), anchor="ls")
        lay = lay.filter(ImageFilter.GaussianBlur(radius)).resize((bw * self.k, bh * self.k), Image.BILINEAR)
        self._put(lay, box[0], box[1])

    # -- layers
    def _put(self, lay, x, y):
        """Composite an RGBA layer whose top-left sits at design (x, y), clipped to the canvas."""
        px, py = round(x * self.k), round(y * self.k)
        sx, sy = max(0, -px), max(0, -py)
        ex, ey = min(lay.width, self.im.width - px), min(lay.height, self.im.height - py)
        if ex <= sx or ey <= sy:
            return
        self.im.alpha_composite(lay.crop((sx, sy, ex, ey)), (px + sx, py + sy))

    def layer(self, box, fn, ss=2):
        """Draw `fn(draw, t)` on a transparent layer over `box` (design px) and composite it. `t` maps a
        design coordinate measured from the box's top-left to layer pixels. Drawn `ss` times larger than the
        canvas and averaged down, so curves are smooth."""
        x0, y0, x1, y1 = box
        k = self.k * ss
        lw, lh = max(1, math.ceil((x1 - x0) * self.k)), max(1, math.ceil((y1 - y0) * self.k))
        lay = Image.new("RGBA", (lw * ss, lh * ss), (0, 0, 0, 0))
        fn(ImageDraw.Draw(lay), lambda v: v * k)
        if ss != 1:
            lay = lay.reduce(ss)                 # an exact 2x2 average: what supersampling means, and far cheaper
        self._put(lay, x0, y0)

    def glow(self, box, color, radius=20, alpha=80, shape="rect", corner=24, grow=0):
        """A blurred patch of colour behind something. It is soft by definition, so it is drawn at a fraction of the
        size (the bigger the blur, the smaller) and enlarged, which costs a fraction of blurring it at full size."""
        x0, y0, x1, y1 = box
        q = max(1, min(16, round(radius / 5)))                     # design px per drawn px
        pad = radius * 3
        w, h = math.ceil((x1 - x0 + 2 * pad) / q), math.ceil((y1 - y0 + 2 * pad) / q)
        lay = Image.new("RGBA", (w, h), color + (0,))
        sh = [(pad - grow) / q, (pad - grow) / q, (pad + (x1 - x0) + grow) / q, (pad + (y1 - y0) + grow) / q]
        dr = ImageDraw.Draw(lay)
        if shape == "ellipse":
            dr.ellipse(sh, fill=color + (alpha,))
        else:
            dr.rounded_rectangle(sh, radius=corner / q, fill=color + (alpha,))
        lay = lay.filter(ImageFilter.GaussianBlur(max(0.6, radius / q)))
        lx, ly = x0 - pad, y0 - pad
        vx0, vy0 = max(0, int((0 - lx) // q)), max(0, int((0 - ly) // q))              # what lands on the canvas
        vx1, vy1 = min(w, math.ceil((self.w - lx) / q)), min(h, math.ceil((self.h - ly) / q))
        if vx1 <= vx0 or vy1 <= vy0:
            return
        lay = lay.crop((vx0, vy0, vx1, vy1))
        lay = lay.resize((round(lay.width * q * self.k), round(lay.height * q * self.k)), Image.BICUBIC)
        self._put(lay, lx + vx0 * q, ly + vy0 * q)

    def panel(self, box, radius=26, fill=(15, 11, 34, 238), border=(128, 86, 255, 200), width=2, glow=VIOLET):
        x0, y0, x1, y1 = box
        if glow:
            self.glow(box, glow, radius=16, alpha=46, corner=radius, grow=2)

        def draw(dr, t):
            dr.rounded_rectangle((t(0), t(0), t(x1 - x0) - 1, t(y1 - y0) - 1), radius=t(radius), fill=fill,
                                 outline=border, width=round(t(width)))
        self.layer(box, draw)

    def line_across(self, x0, x1, y, color=(255, 255, 255, 60), width=2):
        def draw(dr, t):
            dr.line((t(0), t(width), t(x1 - x0), t(width)), fill=color, width=round(t(width)))
        self.layer((x0, y - width, x1, y + width * 2), draw, ss=1)

    def bars(self, box, heights, stops, alpha=255, width=None, gap=None, round_ends=True):
        """A little waveform: vertical bars, centred on the box's middle, coloured left to right."""
        x0, y0, x1, y1 = box
        n = len(heights)
        gap = gap if gap is not None else (x1 - x0) / (n * 3.2)
        width = width if width is not None else ((x1 - x0) - gap * (n - 1)) / n
        cols = _ramp(stops, n)

        def draw(dr, t):
            mid = (y1 - y0) / 2
            for i, hh in enumerate(heights):
                bx = i * (width + gap)
                half = max(width / 2, (y1 - y0) * hh / 2)
                r = t(width / 2) if round_ends else 0
                dr.rounded_rectangle((t(bx), t(mid - half), t(bx + width), t(mid + half)), radius=r, fill=cols[i] + (alpha,))
        self.layer(box, draw)

    def paste_logo(self, x, y, size, radius=0.22):
        logo = _logo()
        if logo is None:
            return
        px = round(size * self.k)
        img = logo.resize((px, px), Image.LANCZOS)
        mask = Image.new("L", (px * 2, px * 2), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, px * 2 - 1, px * 2 - 1), radius=px * 2 * radius, fill=255)
        img.putalpha(mask.resize((px, px), Image.LANCZOS))
        self.glow((x, y, x + size, y + size), PINK, radius=size * 0.25, alpha=70, corner=size * 0.22)
        self._put(img, x, y)

    def png(self, out_size):
        small = (self.im.reduce(self.k) if (self.w, self.h) == tuple(out_size) and self.k > 1
                 else self.im.resize(out_size, Image.LANCZOS)).convert("RGB")
        buf = io.BytesIO()
        small.save(buf, "PNG", compress_level=6)
        return buf.getvalue()


# ---- the pieces ---------------------------------------------------------------------------------------------

@lru_cache(maxsize=3)
def _background(kind):
    """The dark ground and its lights, for one shape of card. The same for every card, and soft, so it is drawn
    once at one pixel per design pixel and kept (a few MB) instead of being blurred again for every render."""
    w, h = SIZES[kind]
    art = Art(w, h, k=1)
    # Violet light rising from the bottom-left, a cooler hint top-right: the mockup's two lights.
    art.glow((-w * 0.25, h * 0.62, w * 0.55, h * 1.25), VIOLET, radius=h * 0.12, alpha=120, shape="ellipse")
    art.glow((w * 0.62, -h * 0.28, w * 1.2, h * 0.3), CYAN, radius=h * 0.1, alpha=16, shape="ellipse")
    art.glow((w * 0.7, h * 0.78, w * 1.2, h * 1.2), PINK, radius=h * 0.1, alpha=26, shape="ellipse")
    return art.im.convert("RGB")


def canvas(kind):
    w, h = SIZES[kind]
    return Art(w, h, base=_background(kind))


def wordmark(art, x, y, size, align="l"):
    """MusicConnectZ: Music in white, ConnectZ in the house orange."""
    a, b = "Music", "ConnectZ"
    wa, wb = art.width(a, "black", size, -size * 0.02), art.width(b, "black", size, -size * 0.02)
    total = wa + wb + size * 0.01
    x0 = x if align == "l" else x - total / 2 if align == "m" else x - total
    art.text(x0, y, a, "black", size, WHITE, tracking=-size * 0.02)
    art.text(x0 + wa + size * 0.01, y, b, "black", size, EMBER, tracking=-size * 0.02)
    return total


def tagline(art, cx, y, size, side=True):
    s = TAGLINE
    tr = size * 0.32
    w = art.width(s, "semi", size, tr)
    art.text(cx, y, s, "semi", size, LAVENDER, "m", tr, base="m")
    if side:
        gap = size * 1.2
        ln = size * 4.2
        art.line_across(cx - w / 2 - gap - ln, cx - w / 2 - gap, y, (150, 110, 255, 150), 2)
        art.line_across(cx + w / 2 + gap, cx + w / 2 + gap + ln, y, (150, 110, 255, 150), 2)


def caption_pill(art, cx, y, text, color, size, align="m"):
    """The rung a number earned (or, when it earned none, the coach and genre), in a rounded outline."""
    tr = size * 0.22
    w = art.width(text, "bold", size, tr)
    padx, pady = size * 0.95, size * 0.62
    x0 = cx - w / 2 if align == "m" else cx
    box = (x0 - padx, y - size * 0.5 - pady, x0 + w + padx, y + size * 0.5 + pady)
    art.glow(box, color, radius=size * 0.5, alpha=40, corner=(box[3] - box[1]) / 2)

    def draw(dr, t):
        dr.rounded_rectangle((t(0), t(0), t(box[2] - box[0]) - 1, t(box[3] - box[1]) - 1), radius=t((box[3] - box[1]) / 2),
                             fill=color + (34,), outline=color + (210,), width=round(t(2)))
    art.layer(box, draw)
    art.text(x0, y, text, "bold", size, color, tracking=tr, base="m")
    return box


def score_label(art, x0, x1, y, text, size):
    """— SINGZ SCORE —: small spaced capitals between two thin lines."""
    cx = (x0 + x1) / 2
    size = art.fit(text, "bold", size, (x1 - x0) * 0.62, size * 0.22, floor=0.6)
    tr = size * 0.3
    w = art.width(text, "bold", size, tr)
    art.text(cx, y, text, "bold", size, (235, 230, 255), "m", tr, base="m")
    gap = size * 0.9
    for a, b in ((x0, cx - w / 2 - gap), (cx + w / 2 + gap, x1)):
        if b - a > 20:
            art.line_across(a, b, y, (150, 110, 255, 170), 2)


def hero_score(art, cx, baseline, max_w, shown, size):
    """The overall, as big as the column allows, with /10 beside it. Returns the digits' top edge."""
    size = size
    while size > 60:
        w = art.width(shown, "black", size, -size * 0.03) + size * 0.1 + art.width("/10", "black", size * 0.42, -size * 0.01)
        if w <= max_w:
            break
        size *= 0.96
    small = size * 0.42
    wd = art.width(shown, "black", size, -size * 0.03)
    wt = art.width("/10", "black", small, -small * 0.01)
    gap = size * 0.1
    x0 = cx - (wd + gap + wt) / 2
    art.glow_text(x0, baseline, shown, "black", size, PURPLE, radius=size * 0.09, alpha=120)
    art.text(x0, baseline, shown, "black", size, WHITE, tracking=-size * 0.03)
    art.text(x0 + wd + gap, baseline, "/10", "black", small, (214, 207, 255), tracking=-small * 0.01)
    return baseline - size * 0.73


def pulse_line(art, x0, x1, y, amp):
    """The little heartbeat under the score: a line with one blip. Decoration, and drawn as such: it is the same
    shape for every card and carries no data."""
    cx = (x1 + x0) / 2

    def draw(dr, t):
        mid = t(amp * 1.2)
        pts = [(t(0), mid), (t(cx - x0 - amp * 2.2), mid)]
        for dx, dy in ((-1.2, 0), (-0.7, -0.5), (-0.2, 0.8), (0.3, -1.0), (0.8, 0.5), (1.3, 0)):
            pts.append((t(cx - x0 + dx * amp * 1.3), mid + t(dy * amp)))
        pts += [(t(cx - x0 + amp * 2.2), mid), (t(x1 - x0), mid)]
        dr.line(pts, fill=PURPLE + (200,), width=round(t(2)), joint="curve")
    art.layer((x0, y - amp * 1.4, x1, y + amp * 2.6), draw)


def radar_points(values, cx, cy, radius, top=10.0):
    """Where each score sits on its spoke: `value / top` of the way out, the first spoke straight up and the rest
    clockwise. The whole chart is these points, so a test can hold every vertex to the number it came from."""
    n = len(values)
    return [(cx + radius * (v / top) * math.cos(-math.pi / 2 + 2 * math.pi * i / n),
             cy + radius * (v / top) * math.sin(-math.pi / 2 + 2 * math.pi * i / n)) for i, v in enumerate(values)]


def radar(art, box, parts, name_size, value_size):
    """A radar of the take's own numbers, drawn only from `parts` [{label, value}]: each spoke is one real score
    out of ten, the polygon joins them, and every spoke is named with its number. Under three real numbers there
    is no shape to draw, and nothing is drawn."""
    n = len(parts)
    if n < 3:
        return False
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    names = [plain(p["label"]).upper() or "—" for p in parts]
    vals = [max(0.0, min(10.0, float(p["value"]))) for p in parts]
    angles = [-math.pi / 2 + 2 * math.pi * i / n for i in range(n)]
    tr = name_size * 0.1
    gap = name_size * 0.55

    def label_boxes(R):
        """Where each spoke's name and number go. Top and bottom spokes carry both on one line, which keeps the
        chart tall; the sides stack them, which keeps it narrow."""
        out = []
        for i, a in enumerate(angles):
            ca, sa = math.cos(a), math.sin(a)
            vtxt = _num(vals[i])
            wv = art.width(vtxt, "black", value_size)
            px, py = cx + (R + name_size * 0.9) * ca, cy + (R + name_size * 0.9) * sa
            if abs(ca) < 0.3:
                nm = names[i]
                wn = art.width(nm, "semi", name_size, tr)
                bw, bh = wn + gap + wv, value_size * 1.1
                bx = px - bw / 2
                by = py - bh if sa < 0 else py
                out.append({"box": (bx, by, bx + bw, by + bh), "inline": True, "lines": [nm], "wn": wn, "v": vtxt})
            else:
                lines = _name_lines(art, names[i], name_size, max(60, (x1 - x0) * 0.26))
                wn = max(art.width(s, "semi", name_size, tr) for s in lines)
                bw, bh = max(wn, wv), len(lines) * name_size * 1.2 + value_size * 1.1
                bx = px if ca > 0 else px - bw
                by = py - bh / 2
                out.append({"box": (bx, by, bx + bw, by + bh), "inline": False, "lines": lines, "wn": wn, "v": vtxt})
        return out

    R = min(x1 - x0, y1 - y0) * 0.5
    for _ in range(16):                       # shrink until every label sits inside the box
        lb = label_boxes(R)
        over = max(max(x0 - b["box"][0], b["box"][2] - x1, y0 - b["box"][1], b["box"][3] - y1, 0) for b in lb)
        if over <= 0:
            break
        R -= over + 1.5
    R = max(R, 24)
    lb = label_boxes(R)

    art.glow((cx - R, cy - R, cx + R, cy + R), VIOLET, radius=R * 0.35, alpha=60, shape="ellipse")

    def verts(r):
        return [(cx - x0 + r * math.cos(a), cy - y0 + r * math.sin(a)) for a in angles]

    def grid(dr, t):
        for ring in (0.2, 0.4, 0.6, 0.8, 1.0):
            pts = [(t(px), t(py)) for px, py in verts(R * ring)]
            dr.line(pts + [pts[0]], fill=(190, 170, 255, 110 if ring == 1.0 else 52), width=round(t(1.6 if ring == 1.0 else 1.1)), joint="curve")
        for px, py in verts(R):
            dr.line((t(cx - x0), t(cy - y0), t(px), t(py)), fill=(190, 170, 255, 46), width=round(t(1.1)))
    art.layer(box, grid)

    # Each vertex sits at value / 10 of the way out its spoke: the stored score, not rounded or adjusted.
    pts = radar_points(vals, cx - x0, cy - y0, R)

    # The shape is filled violet fading to cyan: drawn once as a mask so the fill is a real gradient.
    bw, bh = round((x1 - x0) * art.k), round((y1 - y0) * art.k)
    mask = Image.new("L", (bw * 2, bh * 2), 0)
    ImageDraw.Draw(mask).polygon([(px * art.k * 2, py * art.k * 2) for px, py in pts], fill=255)
    mask = mask.reduce(2).point(lambda p: int(p * 0.62))
    fill = gradient(bw, bh, [(0, (150, 96, 255)), (0.55, (110, 70, 235)), (1, (40, 190, 235))], vertical=True)
    art.im.paste(fill.convert("RGBA"), (round(x0 * art.k), round(y0 * art.k)), mask)

    def edge(dr, t):
        p = [(t(px), t(py)) for px, py in pts]
        dr.line(p + [p[0]], fill=LAVENDER + (255,), width=round(t(max(2.4, R * 0.022))), joint="curve")
        r = max(3.6, R * 0.04)
        for (px, py), v in zip(pts, vals):
            dr.ellipse((t(px - r * 1.7), t(py - r * 1.7), t(px + r * 1.7), t(py + r * 1.7)), fill=tone(v) + (70,))
            dr.ellipse((t(px - r), t(py - r), t(px + r), t(py + r)), fill=WHITE + (255,), outline=tone(v) + (255,), width=round(t(1.8)))
    art.layer(box, edge)

    name_col = (226, 220, 250)
    for i, item in enumerate(lb):
        bx, by, ex, ey = item["box"]
        v = vals[i]
        if item["inline"]:
            base = ey - value_size * 0.2
            art.text(bx, base - (value_size - name_size) * 0.45, item["lines"][0], "semi", name_size, name_col, tracking=tr)
            art.text(ex, base, item["v"], "black", value_size, tone(v), "r")
        else:
            ca = math.cos(angles[i])
            align, ax = ("l", bx) if ca > 0 else ("r", ex)
            ty = by
            for ln in item["lines"]:
                ty += name_size * 1.2
                art.text(ax, ty - name_size * 0.2, ln, "semi", name_size, name_col, align, tr)
            art.text(ax, ty + value_size * 0.95, item["v"], "black", value_size, tone(v), align)
    return True


def _name_lines(art, name, size, max_w):
    """A long dimension name onto two lines at a space; one word is never cut."""
    if art.width(name, "semi", size, size * 0.1) <= max_w or " " not in name:
        return [name]
    words = name.split()
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        m = max(art.width(a, "semi", size, size * 0.1), art.width(b, "semi", size, size * 0.1))
        if best is None or m < best[0]:
            best = (m, [a, b])
    return best[1]


def _num(v):
    """A score as the coach gave it: 9 is "9", 9.5 is "9.5". Never an invented decimal."""
    v = float(v)
    return str(int(v)) if v == int(v) else f"{v:.1f}"


def legend(art, box, parts, name_size, value_size):
    """The same numbers as a list, for the story, where the radar has the room beside it."""
    x0, y0, x1, y1 = box
    n = len(parts)
    step = (y1 - y0) / max(n, 1)
    for i, p in enumerate(parts):
        yy = y0 + step * (i + 0.5)
        v = float(p["value"])
        art.glow((x0, yy - 6, x0 + 12, yy + 6), tone(v), radius=6, alpha=140, shape="ellipse")
        art.d.ellipse(((x0) * art.k, (yy - 6) * art.k, (x0 + 12) * art.k, (yy + 6) * art.k), fill=tone(v) + (255,))
        label = plain(p["label"])
        size = art.fit(label, "semi", name_size, (x1 - x0) - 36 - art.width(_num(v), "black", value_size) - 12)
        art.text(x0 + 28, yy, label, "semi", size, (226, 220, 250), base="m")
        art.text(x1, yy, _num(v), "black", value_size, tone(v), "r", base="m")


def icon_feedback(art, cx, cy, r):
    art.glow((cx - r, cy - r, cx + r, cy + r), VIOLET, radius=r * 0.5, alpha=90, shape="ellipse")

    def draw(dr, t):
        dr.ellipse((t(0), t(0), t(2 * r) - 1, t(2 * r) - 1), fill=(46, 28, 110, 235), outline=(150, 110, 255, 230), width=round(t(2)))
    art.layer((cx - r, cy - r, cx + r, cy + r), draw)
    art.bars((cx - r * 0.62, cy - r * 0.55, cx + r * 0.62, cy + r * 0.55), [0.34, 0.62, 0.96, 0.7, 0.44, 0.2], [(0, CYAN), (1, PURPLE)],
             width=max(3, r * 0.1), gap=r * 0.07)


def icon_drill(art, cx, cy, r):
    art.glow((cx - r, cy - r, cx + r, cy + r), VIOLET, radius=r * 0.5, alpha=90, shape="ellipse")

    def draw(dr, t):
        o = r
        for rr, w in ((r * 0.92, 2.6), (r * 0.62, 2.6), (r * 0.3, 0)):
            if w:
                dr.ellipse((t(o - rr), t(o - rr), t(o + rr), t(o + rr)), outline=(176, 128, 255, 255), width=round(t(w)))
            else:
                dr.ellipse((t(o - rr), t(o - rr), t(o + rr), t(o + rr)), fill=(176, 128, 255, 255))
        a, b = (o + r * 0.08, o - r * 0.08), (o + r * 0.95, o - r * 0.95)
        dr.line((t(a[0]), t(a[1]), t(b[0]), t(b[1])), fill=CYAN + (255,), width=round(t(3)))
        dr.polygon([(t(b[0] + r * 0.02), t(b[1] - r * 0.02)), (t(b[0] - r * 0.3), t(b[1] + r * 0.04)), (t(b[0] - r * 0.04), t(b[1] + r * 0.3))], fill=CYAN + (255,))
    art.layer((cx - r, cy - r, cx + r * 1.15, cy + r), draw)


def info_panel(art, box, kind, headline, tag=None, scale=1.0):
    """FEEDBACK or SUGGESTED DRILL: an icon, a spaced label, the line, and (for a drill) what it builds and for
    how long, in one tag at the foot."""
    x0, y0, x1, y1 = box
    art.panel(box)
    r = min((y1 - y0) * 0.27, 50 * scale)
    icx, icy = x0 + r + 26 * scale, (y0 + y1) / 2
    (icon_feedback if kind == "feedback" else icon_drill)(art, icx, icy, r)
    tx = icx + r + 24 * scale
    tw = x1 - 24 * scale - tx
    label = "FEEDBACK" if kind == "feedback" else "SUGGESTED DRILL"
    lsz = 17 * scale
    art.text(tx, y0 + 38 * scale, label, "bold", lsz, LAVENDER, tracking=lsz * 0.24)
    hsz = art.fit(headline, "bold", 34 * scale, tw, floor=0.7)
    lines = _wrap(art, headline, "bold", hsz, tw, 3 if kind == "feedback" else 2)
    ly = y0 + 38 * scale + hsz * 1.5
    for ln in lines:
        art.text(tx, ly, ln, "bold", hsz, WHITE)
        ly += hsz * 1.2
    if tag:
        ty = y1 - 32 * scale
        tsz = art.fit(tag, "bold", 15 * scale, tw - 30 * scale, tracking=15 * scale * 0.16)
        w = art.width(tag, "bold", tsz, tsz * 0.16) + 30 * scale
        tb = (tx, ty - 17 * scale, tx + w, ty + 17 * scale)

        def draw(dr, t):
            dr.rounded_rectangle((t(0), t(0), t(tb[2] - tb[0]) - 1, t(tb[3] - tb[1]) - 1), radius=t(17 * scale), fill=(60, 36, 140, 190),
                                 outline=(140, 100, 255, 200), width=round(t(1.6)))
        art.layer(tb, draw)
        art.text(tx + 15 * scale, ty, tag, "bold", tsz, (214, 200, 255), tracking=tsz * 0.16, base="m")


def _wrap(art, text, weight, size, width, max_lines):
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if art.width(trial, weight, size) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" .,;:”") + "…"
    return lines


def quote_block(art, x, y, width, text, size, max_lines, color=(214, 208, 240)):
    lines = _wrap(art, text, "medium", size, width, max_lines)
    for i, ln in enumerate(lines):
        art.text(x, y + i * size * 1.34, ln, "medium", size, color)
    return len(lines) * size * 1.34


def footer(art, cx, y, width, d, scale=1.0):
    """Try free on MusicConnectZ, who made it and whether they said so, and where to go."""
    bars_w, gap = 92 * scale, 22 * scale
    size = art.fit("Try free on MusicConnectZ", "black", 48 * scale, width - 2 * (bars_w + gap))
    a, b = "Try free on ", "MusicConnectZ"
    wa, wb = art.width(a, "bold", size), art.width(b, "black", size)
    x0 = cx - (wa + wb) / 2
    art.text(x0, y, a, "bold", size, WHITE)
    art.gradient_text(x0 + wa, y, b, "black", size, [(0, PURPLE), (1, PINK)])
    wave = [0.3, 0.55, 0.9, 0.6, 0.35, 0.75, 0.45, 0.25]
    top, bottom = y - size * 0.62, y + size * 0.02
    art.bars((x0 - gap - bars_w, top, x0 - gap, bottom), wave, [(0, VIOLET), (1, CYAN)], alpha=150)
    art.bars((x0 + wa + wb + gap, top, x0 + wa + wb + gap + bars_w, bottom), wave[::-1], [(0, CYAN), (1, VIOLET)], alpha=150)
    line = _human_line(d)
    ls = art.fit(line, "medium", 22 * scale, width)
    art.text(cx, y + size * 0.95, line, "medium", ls, (205, 198, 232), "m")
    art.text(cx, y + size * 0.95 + ls * 1.5, SITE, "semi", 20 * scale, MUTED, "m", tracking=20 * scale * 0.08)


def by_line(d):
    """@handle · genre, or just the genre, or nothing."""
    bits = [f"@{d['username']}"] if d.get("username") else []
    if d.get("genre"):
        bits.append(clean(d["genre"], 28))
    return "  ·  ".join(bits)


def header_label(d):
    label = clean(d.get("label"), 24).upper()
    if d.get("progress"):
        return f"{label} GLOW-UP"
    if d.get("recap"):
        return f"{label} · MY MONTH"
    if d.get("challenge"):
        return f"{label} · {clean(d['challenge'], 16).upper()} CHALLENGE"
    return f"{label} SCORE"


def caption(d, facts, tier=True):
    """(text, colour) for the pill under the number: the climb for a glow-up, else the rung it earned. The rank panel
    carries the rung now (`tier=False`), so the pill is only the climb: the same fact twice is one fact and some noise."""
    pr = d.get("progress")
    if isinstance(pr, dict) and pr.get("was") is not None and pr.get("now") is not None:
        return f"{_num(pr['was'])} → {_num(pr['now'])}", GOLD
    t = facts.get("tier")
    if tier and isinstance(t, dict) and t.get("name"):
        return clean(t["name"], 14).upper(), TIER_COLOR.get(t.get("key"), LAVENDER)
    return None, None


def extras_text(d):
    """HookZ 8 · FeelZ 7 · longing, the same numbers the page shows (scoreshare.extras_line says the same)."""
    bits = []
    for x in (d.get("extras") or []):
        if isinstance(x, dict) and isinstance(x.get("value"), (int, float)):
            bits.append(f"{clean(str(x.get('label', '')).split(' ')[0], 12)} {_num(x['value'])}")
            if x.get("key") == "feelz" and x.get("emotion"):
                bits.append(clean(x["emotion"], 20))
    return "  ·  ".join(b for b in bits if b.strip())


# ---- the RankZ rank ------------------------------------------------------------------------------------------

RUNG_STATES = ("earned", "passed", "next", "locked")


def rung_states(ladder, earned_key, next_key):
    """Where each rung stands for this number: the one earned, the ones below it passed, the next one, and the rest
    still to climb. The same four states the app draws (`rungStates` in scoreCard.js), over the ladder the server sent."""
    at = next((i for i, r in enumerate(ladder) if r["key"] == earned_key), -1)
    return [{**r, "state": ("earned" if r["key"] == earned_key else "passed" if i < at
                            else "next" if r["key"] == next_key else "locked")} for i, r in enumerate(ladder)]


def rank_lines(f):
    """What the rank panel says, as three plain strings: the rung earned, what it asks, and what is next. Every number
    is the ladder's or the gap the server worked out; with nothing earned yet it names the first rung as the one to win."""
    tier, nxt = f.get("tier"), f.get("next")
    if isinstance(tier, dict) and tier.get("name"):
        name = clean(tier["name"], 14).upper()
        floor = f"{_num(tier['at'])} or more" if isinstance(tier.get("at"), (int, float)) else ""
    else:
        name, floor = "NOT YET", ""
    if isinstance(nxt, dict) and nxt.get("name") and isinstance(nxt.get("at"), (int, float)):
        gap = nxt.get("gap")
        line = f"Next: {clean(nxt['name'], 14)} at {_num(nxt['at'])}" + (f"  ·  {_num(gap)} to go" if isinstance(gap, (int, float)) else "")
    elif isinstance(tier, dict) and tier.get("name"):
        line = "Top of the ladder"
    else:
        line = ""
    return name, floor, line


def _tile_paste(art, x, y, size, key, color, lit=True):
    """One rung's badge art as a rounded tile with a coloured edge; dimmed (and its light turned down) when it is the
    rung still to win rather than the one earned."""
    tile = _tile(key)
    if tile is None:
        return False
    px = round(size * art.k)
    img = tile.resize((px, px), Image.LANCZOS)
    if not lit:
        img = Image.blend(img, Image.new("RGBA", img.size, BG + (255,)), 0.55)
    mask = Image.new("L", (px * 2, px * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, px * 2 - 1, px * 2 - 1), radius=px * 2 * 0.2, fill=255)
    img.putalpha(mask.resize((px, px), Image.LANCZOS))
    art.glow((x, y, x + size, y + size), color, radius=size * 0.22, alpha=96 if lit else 26, corner=size * 0.2)
    art._put(img, x, y)

    def edge(dr, t):
        dr.rounded_rectangle((t(1), t(1), t(size) - 1, t(size) - 1), radius=t(size * 0.2),
                             outline=color + (235 if lit else 120,), width=max(1, round(t(2.4))))
    art.layer((x, y, x + size, y + size), edge)
    return True


def rung_dots(art, box, rungs, scale=1.0):
    """The ladder as a row of dots, one per rung with its threshold under it: the earned one lit, the ones passed
    filled, the next outlined, the rest dim. Thresholds are the server's numbers, drawn as given."""
    x0, y0, x1, y1 = box
    n = len(rungs)
    if n < 2:
        return
    r = 11 * scale
    cy = y0 + (y1 - y0) * 0.4
    xs = [x0 + r + i * ((x1 - x0) - 2 * r) / (n - 1) for i in range(n)]
    art.line_across(xs[0], xs[-1], cy, (255, 255, 255, 46), 2)
    for x, rung in zip(xs, rungs):
        col, st = TIER_COLOR.get(rung["key"], LAVENDER), rung["state"]
        if st == "earned":
            art.glow((x - r, cy - r, x + r, cy + r), col, radius=r * 1.1, alpha=150, shape="ellipse")

        def draw(dr, t, st=st, col=col):
            o = 3
            bb = (t(o), t(o), t(o + 2 * r), t(o + 2 * r))
            if st == "earned":
                dr.ellipse(bb, fill=col + (255,), outline=WHITE + (255,), width=max(1, round(t(2.4))))
            elif st == "passed":
                dr.ellipse(bb, fill=col + (165,))
            elif st == "next":
                dr.ellipse(bb, outline=col + (235,), width=max(1, round(t(2.4))))
            else:
                dr.ellipse(bb, fill=(64, 58, 98, 255))
        art.layer((x - r - 3, cy - r - 3, x + r + 3, cy + r + 3), draw)
        shade = WHITE if st == "earned" else col if st == "next" else (214, 207, 255) if st == "passed" else DIM
        art.text(x, cy + r + 21 * scale, _num(rung["at"]), "bold", 13 * scale, shade, "m")


def rank_panel(art, box, f, scale=1.0, dots=True):
    """RANKZ: the rung's own badge art, its name and what it asks, what is next and how far, and (when there is
    room) the whole ladder as dots. All of it comes from the ladder and the number; nothing here is a default."""
    x0, y0, x1, y1 = box
    h = y1 - y0
    tier, nxt = f.get("tier"), f.get("next")
    earned = tier.get("key") if isinstance(tier, dict) else None
    shown = earned or (nxt.get("key") if isinstance(nxt, dict) else None)
    color = TIER_COLOR.get(shown, LAVENDER)
    art.panel(box, border=color + (190,), glow=color)
    pad = h * 0.13
    side = h - 2 * pad
    if shown:
        _tile_paste(art, x0 + pad, y0 + pad, side, shown, color, lit=bool(earned))
    name, floor, line = rank_lines(f)
    tx = x0 + pad + side + h * 0.2
    dx0 = x0 + (x1 - x0) * 0.58
    rungs = rung_states(f.get("ladder") or [], earned, nxt.get("key") if isinstance(nxt, dict) else None)
    show_dots = dots and len(rungs) >= 2
    tw = (dx0 - h * 0.18 if show_dots else x1 - h * 0.2) - tx
    lab = h * 0.125
    art.text(tx, y0 + h * 0.27, "RANKZ", "bold", lab, LAVENDER, tracking=lab * 0.24, base="s")
    nsz = art.fit(name, "black", h * 0.34, tw * (0.62 if floor else 1.0), floor=0.6)
    nw = art.text(tx, y0 + h * 0.6, name, "black", nsz, color if earned else (214, 207, 255))
    if floor:
        fsz = h * 0.15
        if nw + h * 0.12 + art.width(floor, "medium", fsz) <= tw:
            art.text(tx + nw + h * 0.12, y0 + h * 0.6, floor, "medium", fsz, MUTED)
    if line:
        lsz = art.fit(line, "semi", h * 0.16, tw, floor=0.7)
        art.text(tx, y0 + h * 0.86, line, "semi", lsz, (222, 216, 246))
    if show_dots:
        rung_dots(art, (dx0, y0 + h * 0.12, x1 - h * 0.22, y1 - h * 0.05), rungs, scale=h / 108)


# ---- the three shapes -------------------------------------------------------------------------------------------

def _facts(d):
    f = d.get("card") if isinstance(d.get("card"), dict) else {}
    parts = [p for p in (f.get("parts") or []) if isinstance(p, dict) and isinstance(p.get("value"), (int, float))
             and not isinstance(p.get("value"), bool) and p.get("label")]
    ladder = [r for r in (f.get("ladder") or _server_ladder()) if isinstance(r, dict) and r.get("key") and isinstance(r.get("at"), (int, float))]
    return {"parts": parts, "tier": f.get("tier"), "next": f.get("next"), "ladder": ladder,
            "feedback": clean(f.get("feedback"), 120),
            "drill": f.get("drill") if isinstance(f.get("drill"), dict) and f["drill"].get("title") else None}


def _drill_texts(drill):
    """(name, tag) of the suggested drill: "Hiss ladder", "BUILDS BREATH · 5 MIN"."""
    if not drill:
        return None, None
    bits = []
    if drill.get("builds"):
        bits.append(f"BUILDS {clean(drill['builds'], 22).upper()}")
    if isinstance(drill.get("minutes"), (int, float)) and not isinstance(drill.get("minutes"), bool) and drill["minutes"] > 0:
        bits.append(f"{int(drill['minutes'])} MIN")
    return clean(drill["title"], 40), "  ·  ".join(bits) or None


def _human_line(d):
    if d.get("human") and d.get("username"):
        return f"Human-made — declared by @{d['username']}. The AI coach scored it."
    return "Scored by the AI coach."


def _left_column(art, d, f, x0, x1, label_y, base_y, hero_max, sizes):
    """The score and everything that hangs from it: what the number is of, the number, the rung it earned, who
    made it, and HookZ / FeelZ when the coach gave them. `sizes` is (label, pill, by, extras, pulse amplitude)."""
    ls, ps, bs, es, amp = sizes
    cx = (x0 + x1) / 2
    score = str(d.get("shown") or d["score"])
    score_label(art, x0, x1, label_y, header_label(d), ls)
    hero_score(art, cx, base_y, x1 - x0, score, hero_max)
    y = base_y + hero_max * 0.18
    pulse_line(art, x0 + (x1 - x0) * 0.12, x1 - (x1 - x0) * 0.12, y, amp)
    y += ps * 2.15
    cap, col = caption(d, f, tier=False)
    if cap:
        caption_pill(art, cx, y, cap, col, ps)
        y += ps * 2.25
    by = by_line(d)
    if by:
        art.text(cx, y, by, "semi", art.fit(by, "semi", bs, x1 - x0), MUTED, "m")
        y += bs * 1.7
    ex = extras_text(d)
    if ex:
        art.text(cx, y, ex, "bold", art.fit(ex, "bold", es, x1 - x0), (244, 114, 182), "m")
        y += es * 1.5
    return y


def brand_row(art, cx, top, logo, size):
    """The logo and the wordmark as one group, centred on `cx`."""
    wa = art.width("Music", "black", size, -size * 0.02)
    wb = art.width("ConnectZ", "black", size, -size * 0.02)
    gap = size * 0.34
    x0 = cx - (logo + gap + wa + wb + size * 0.01) / 2
    art.paste_logo(x0, top, logo)
    wordmark(art, x0 + logo + gap, top + logo * 0.5 + size * 0.36, size)


def draw_square(d, f):
    art = canvas(SQUARE)
    brand_row(art, 540, 26, 62, 46)
    tagline(art, 540, 110, 13)
    rank_panel(art, (56, 132, 1024, 244), f)

    parts = f["parts"]
    has_radar = len(parts) >= 3
    _left_column(art, d, f, 56, 560 if has_radar else 1024, 292, 500, 232 if has_radar else 270, (22, 21, 22, 22, 8))

    box = (584, 268, 1024, 656)
    art.panel(box)
    if has_radar:
        art.text(804, 306, "SKILL BREAKDOWN", "bold", 17, LAVENDER, "m", 17 * 0.26)
        radar(art, (600, 324, 1008, 648), parts, 15, 22)
    else:
        art.text(804, 306, "COACH'S WORDS", "bold", 17, LAVENDER, "m", 17 * 0.26)
        quote_block(art, 612, 368, 384, f"“{clean(d.get('verdict'), 150)}”" if d.get("verdict") else "", 27, 8)

    fb = f["feedback"] or (clean(d.get("verdict"), 90) if d.get("verdict") else "")
    title, tag = _drill_texts(f["drill"])
    row = (716, 890)
    if fb and title:
        info_panel(art, (56, row[0], 530, row[1]), "feedback", fb)
        info_panel(art, (550, row[0], 1024, row[1]), "drill", title, tag)
    elif fb:
        info_panel(art, (56, row[0], 1024, row[1]), "feedback", fb)
    elif title:
        info_panel(art, (56, row[0], 1024, row[1]), "drill", title, tag)
    art.line_across(56, 1024, 918, (255, 255, 255, 40), 2)
    footer(art, 540, 966, 968, d)
    return art.png(SIZES[SQUARE])


def draw_wide(d, f):
    art = canvas(WIDE)
    parts = f["parts"]
    has_radar = len(parts) >= 3
    art.paste_logo(40, 30, 52)
    wordmark(art, 106, 70, 34)
    art.text(108, 94, TAGLINE, "semi", 11, LAVENDER, tracking=11 * 0.3)

    _left_column(art, d, f, 40, 470, 140, 304, 196, (15, 16, 16, 16, 6))
    rank_panel(art, (40, 440, 470, 534), f, dots=False)

    if has_radar:
        art.panel((496, 32, 820, 520))
        art.text(658, 66, "SKILL BREAKDOWN", "bold", 14, LAVENDER, "m", 14 * 0.26)
        radar(art, (508, 84, 808, 512), parts, 12, 18)
    fb = f["feedback"]
    title, tag = _drill_texts(f["drill"])
    rx0, rx1 = (846 if has_radar else 496), 1160
    if fb:
        info_panel(art, (rx0, 32, rx1, 268), "feedback", fb, scale=0.78)
    if title:
        info_panel(art, (rx0, 284, rx1, 520), "drill", title, tag, scale=0.78)
    art.line_across(40, 1160, 556, (255, 255, 255, 40), 2)
    line = _human_line(d)
    art.text(40, 600, line, "medium", art.fit(line, "medium", 18, 560), (205, 198, 232))
    size = 30
    a, b = "Try free on ", "MusicConnectZ"
    wa, wb = art.width(a, "bold", size), art.width(b, "black", size)
    x0 = 1160 - wa - wb
    art.text(x0, 596, a, "bold", size, WHITE)
    art.gradient_text(x0 + wa, 596, b, "black", size, [(0, PURPLE), (1, PINK)])
    art.text(1160, 618, SITE, "semi", 14, MUTED, "r", 14 * 0.08)
    return art.png(SIZES[WIDE])


def draw_story(d, f):
    art = canvas(STORY)
    parts = f["parts"]
    has_radar = len(parts) >= 3
    art.paste_logo(540 - 48, 104, 96)
    wordmark(art, 540, 298, 72, "m")
    tagline(art, 540, 344, 19)

    y = _left_column(art, d, f, 70, 1010, 416, 682, 300, (28, 26, 28, 28, 11))
    y = max(y, 880) + 6
    rank_panel(art, (56, y, 1024, y + 156), f, scale=1.2)
    y += 156 + 22
    if has_radar:
        art.panel((56, y, 1024, y + 436))
        art.text(540, y + 38, "SKILL BREAKDOWN", "bold", 20, LAVENDER, "m", 20 * 0.26)
        radar(art, (76, y + 56, 650, y + 428), parts, 17, 27)
        legend(art, (680, y + 94, 992, y + 396), parts, 24, 30)
        y += 436 + 20
    fb = f["feedback"] or (clean(d.get("verdict"), 90) if d.get("verdict") else "")
    title, tag = _drill_texts(f["drill"])
    if fb and title:
        info_panel(art, (56, y, 528, y + 184), "feedback", fb, scale=0.86)
        info_panel(art, (552, y, 1024, y + 184), "drill", title, tag, scale=0.86)
    elif fb or title:
        info_panel(art, (56, y, 1024, y + 184), "feedback" if fb else "drill", fb or title, None if fb else tag, scale=0.95)
    art.line_across(56, 1024, 1744, (255, 255, 255, 40), 2)
    footer(art, 540, 1800, 940, d, scale=1.1)
    return art.png(SIZES[STORY])


_DRAWERS = {WIDE: draw_wide, SQUARE: draw_square, STORY: draw_story}


def render_png(d, fmt=WIDE):
    """The card as PNG bytes, drawn from a plain dict (the shape `scoreshare.share_dict` returns)."""
    fmt = fmt if fmt in _DRAWERS else WIDE
    return _DRAWERS[fmt](d, _facts(d))


@lru_cache(maxsize=48)
def _render_key(key, fmt):
    return render_png(json.loads(key), fmt)


def render_cached(d, fmt=WIDE):
    """The same picture, kept for a short while: every social crawler fetches a freshly shared card at once, and a
    card drawn from the same stored numbers is the same bytes."""
    return _render_key(json.dumps(d, sort_keys=True, default=str), fmt if fmt in _DRAWERS else WIDE)
