"""Erzeugt das Tacit-Logo.

  app/web/icon.png         App-Icon (macOS-Form, Terrakotta, elfenbeinfarbene Linie)
  app/web/menubar.png      Symbol fuer die Menueleiste (Vorlage, schwarz auf transparent, 2x)

Idee: geschlossene Lippen als eine einzige Linie, die nach rechts in eine Textzeile mit
Schreibmarke auslaeuft – Ungesagtes wird zu Text.
"""
import math

from PIL import Image, ImageDraw, ImageFilter

BASE = (240, 235, 222)        # Creme
BASE_LIGHT = (250, 247, 239)
INK = (24, 23, 21)            # fast Schwarz

# Kubische Bezierkurven im 1024er-Raster: (Start, Kontrolle 1, Kontrolle 2, Ende)
DX = 0
LIPS = [
    ((250, 520), (290, 470), (350, 428), (392, 428)),   # Oberlippe links
    ((392, 428), (420, 428), (436, 442), (446, 454)),   # Amorbogen
    ((446, 454), (456, 442), (472, 428), (500, 428)),
    ((500, 428), (542, 428), (602, 470), (642, 520)),   # Oberlippe rechts
    ((642, 520), (600, 582), (530, 608), (446, 608)),   # Unterlippe
    ((446, 608), (362, 608), (292, 582), (250, 520)),
]
MOUTH = [((250, 520), (340, 538), (552, 538), (642, 520))]   # Mundspalte
# zwei leise Punkte (das Ungesagte), dann die Schreibmarke
DOTS = [(706, 520), (766, 520)]
CURSOR = [((830, 430), (830, 490), (830, 550), (830, 610))]
# Zeichnung (x 230..830) mittig ins Icon setzen und vergroessern
ICON_FIT = 1.0
ICON_OFF = (512 - 542 * ICON_FIT, 512 - 518 * ICON_FIT)


def bezier(seg, n=160):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = seg
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        yield (a * x0 + b * x1 + c * x2 + d * x3 + DX, a * y0 + b * y1 + c * y2 + d * y3)


def stroke(draw, segs, width, scale, color, offset=(0, 0), fit=1.0):
    r = width * fit * scale / 2
    for seg in segs:
        for x, y in bezier(seg):
            x = (x * fit + offset[0]) * scale
            y = (y * fit + offset[1]) * scale
            draw.ellipse([x - r, y - r, x + r, y + r], fill=color)


def dots(draw, size, scale, color, offset=(0, 0), fit=1.0):
    r = size * fit * scale / 2
    for x, y in DOTS:
        x = ((x + DX) * fit + offset[0]) * scale
        y = (y * fit + offset[1]) * scale
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color)


def squircle_mask(size, inset, n=5.0):
    """macOS-Icon-Form (Superellipse)."""
    s = 4
    big = size * s
    m = Image.new("L", (big, big), 0)
    c = big / 2
    a = (size / 2 - inset) * s
    pts = []
    for i in range(720):
        th = 2 * math.pi * i / 720
        ct, st = math.cos(th), math.sin(th)
        pts.append((c + a * math.copysign(abs(ct) ** (2 / n), ct), c + a * math.copysign(abs(st) ** (2 / n), st)))
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def app_icon():
    S, inset = 1024, 100
    mask = squircle_mask(S, inset)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # weicher Schatten unter dem Icon
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sh.paste((40, 30, 20, 70), (0, 14), mask)
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(20)))

    # Flaeche: eine Farbe, oben links minimal heller (wie Licht auf Ton)
    body = Image.new("RGBA", (S, S))
    px = body.load()
    for y in range(S):
        for x in range(0, S, 1):
            t = min(1.0, math.hypot(x - 250, y - 180) / 1100)
            px[x, y] = tuple(int(BASE_LIGHT[i] + (BASE[i] - BASE_LIGHT[i]) * t) for i in range(3)) + (255,)
    img.paste(body, (0, 0), mask)

    # Linienzeichnung, 4-fach gezeichnet und verkleinert fuer glatte Kanten
    sc = 4
    layer = Image.new("RGBA", (S * sc, S * sc), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    kw = dict(offset=ICON_OFF, fit=ICON_FIT)
    stroke(d, LIPS, 34, sc, INK, **kw)
    stroke(d, MOUTH, 22, sc, INK, **kw)
    dots(d, 36, sc, INK, **kw)
    stroke(d, CURSOR, 34, sc, INK, **kw)
    img = Image.alpha_composite(img, layer.resize((S, S), Image.LANCZOS))

    img.resize((512, 512), Image.LANCZOS).save("app/web/icon.png")


def menubar_icon():
    """Vorlage fuer die Menueleiste: 18 pt hoch, @2x = 36 px. Linien dicker, damit es klein lesbar bleibt."""
    W, H, sc = 44, 36, 16
    layer = Image.new("RGBA", (W * sc, H * sc), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # Zeichnung (x 230..830) in die Flaeche einpassen
    fit = (W - 2) / (850 - 230 + 40)
    off = (1 - (230 - 20) * fit, H / 2 - 518 * fit)
    black = (0, 0, 0, 255)
    stroke(d, LIPS, 58, sc, black, off, fit)
    stroke(d, MOUTH, 40, sc, black, off, fit)

    stroke(d, CURSOR, 58, sc, black, off, fit)
    layer.resize((W, H), Image.LANCZOS).save("app/web/menubar.png")


if __name__ == "__main__":
    app_icon()
    menubar_icon()
    print("ok")
