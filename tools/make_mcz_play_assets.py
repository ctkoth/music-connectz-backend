#!/usr/bin/env python3
"""Music ConnectZ's Google Play art, made from the neon handshake members already know (frontend public/icons/app/icon-1024.png).

The Android app and its listing used to wear the older equaliser mark (make_brand_assets.py): a second identity for one app.

    python tools/make_mcz_play_assets.py

Outputs brand/play/icon-512.png, brand/play/icon-1024.png, brand/play/feature-graphic-1024x500.png and the launcher layers in
android/app/src/mcz/res/drawable-nodpi. A launcher cuts the icon to its own shape, so the art there is the handshake and the notes
without the square frame, inside the middle 66dp of 108 that every shape keeps.
"""
import os

from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "brand", "mcz", "source-1024.png")
PLAY = os.path.join(ROOT, "brand", "play")
RES = os.path.join(ROOT, "android", "app", "src", "mcz", "res", "drawable-nodpi")
CROP = (168, 122, 860, 722)     # the handshake, the notes and the star, without the frame
LAYER = 432                     # 108dp at xxxhdpi
FONTS = ("/usr/share/fonts/opentype/inter/Inter-Bold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


def art():
    return Image.open(SOURCE).convert("RGB").crop(CROP)


def fit(img, width):
    return img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)


def placed(img, side):
    out = Image.new("RGB", (side, side), (0, 0, 0))
    out.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    return out


def foreground():
    return placed(fit(art(), 238), LAYER)


def monochrome():
    """White where the neon is, see-through elsewhere: the launcher tints it."""
    r, g, b = foreground().split()
    alpha = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 0 if v < 70 else min(255, round((v - 70) * 1.7)))
    out = Image.new("RGBA", (LAYER, LAYER), (255, 255, 255, 0))
    out.putalpha(alpha)
    return out


def feature():
    out = Image.new("RGB", (1024, 500), (0, 0, 0))
    hands = fit(art(), 440)
    out.paste(hands, (44, (500 - hands.height) // 2))
    d = ImageDraw.Draw(out)
    path = next((f for f in FONTS if os.path.exists(f)), None)
    font = lambda n: ImageFont.truetype(path, n)     # noqa: E731
    d.text((520, 168), "Music ConnectZ", font=font(56), fill="white")
    d.text((522, 252), "Record a take.", font=font(34), fill=(34, 230, 255))
    d.text((522, 298), "Get it scored.", font=font(34), fill=(255, 61, 154))
    return out


def main():
    os.makedirs(RES, exist_ok=True)
    full = Image.open(SOURCE).convert("RGBA")
    full.save(os.path.join(PLAY, "icon-1024.png"), optimize=True)
    full.resize((512, 512), Image.LANCZOS).save(os.path.join(PLAY, "icon-512.png"), optimize=True)
    feature().save(os.path.join(PLAY, "feature-graphic-1024x500.png"), optimize=True)
    foreground().save(os.path.join(RES, "ic_mcz_foreground.png"), optimize=True)
    monochrome().save(os.path.join(RES, "ic_mcz_monochrome.png"), optimize=True)


if __name__ == "__main__":
    main()
