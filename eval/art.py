"""Artwork for the built-in samples: made-up brands on packs that look like real ones.

The pages are HTML and SVG printed to PDF by Chrome, so the text stays live, as it does in a designer's file.
The planted-error test does not use these. It draws its own plain labels in make_labels.py.
"""
import html
import math
import pathlib
import random
import subprocess
import tempfile

WEB = pathlib.Path(__file__).parent.parent / "web"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHILLI, CREAM, GOLD, PLUM, LEAF, LEAF_DARK = "#cf3517", "#fff3df", "#f6b52c", "#3b0f1c", "#176a57", "#0d4a40"
FONTS = "".join(f"@font-face{{font-family:{name};src:url({(WEB / file).as_uri()});font-weight:{weight}}}" for name, file, weight in (("Anek", "anek.woff2", "100 800"), ("Figtree", "figtree.woff2", "300 900")))


def pdf(pages, size, css):
    """Print pages of HTML at true size, in mm."""
    w, h = size
    with tempfile.TemporaryDirectory() as folder:
        source, out = pathlib.Path(folder) / "label.html", pathlib.Path(folder) / "label.pdf"
        source.write_text(f"<meta charset=utf-8><style>{FONTS}@page{{size:{w}mm {h}mm;margin:0}}*{{box-sizing:border-box;margin:0;padding:0}}"
                          f"body{{font-family:Figtree,Anek;-webkit-print-color-adjust:exact}}section{{position:relative;width:{w}mm;height:{h}mm;overflow:hidden;break-after:page}}section:last-child{{break-after:auto}}"
                          f"section>*{{position:absolute}}svg{{left:0;top:0;width:{w}mm;height:{h}mm}}{css}</style>" + "".join(f"<section class=p{n}>{page}</section>" for n, page in enumerate(pages)))
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files", f"--user-data-dir={folder}/profile", f"--print-to-pdf={out}", source.as_uri()], check=True, capture_output=True, timeout=60)
        return out.read_bytes()


def put(cls, text, x, y, w=None):
    return f'<div class="{cls}" style="left:{x}mm;top:{y}mm;{f"width:{w}mm" if w else ""}">{html.escape(text).replace(chr(10), "<br>")}</div>' if text else ""


def veg_mark(x, y, size, colour):
    ink = {"green": "#00802b", "brown": "#7a3d14"}[colour]
    inner = f'<circle cx="{size / 2}" cy="{size / 2}" r="{size * .27}" fill="{ink}"/>' if colour == "green" else f'<path d="M{size / 2} {size * .24}L{size * .78} {size * .74}H{size * .22}Z" fill="{ink}"/>'
    return f'<g transform="translate({x} {y})"><rect width="{size}" height="{size}" fill="#fff"/><rect x=".45" y=".45" width="{size - .9}" height="{size - .9}" fill="none" stroke="{ink}" stroke-width=".9"/>{inner}</g>'


# ---------- the makhana pouch ----------

def ring(r0, r1, count, shape):
    """Repeat a shape around a circle. The shape is a function of its middle angle and half its width."""
    step = math.tau / count
    return "".join(shape(i * step, step / 2, r0, r1) for i in range(count))


def petal(fill, stroke="none", lines=""):
    def draw(a, half, r0, r1):
        at = lambda r, t: f"{r * math.cos(t):.2f} {r * math.sin(t):.2f}"
        mid = r0 + (r1 - r0) * .5
        body = f'<path d="M{at(r0, a)}Q{at(mid, a - half * 1.25)} {at(r1, a)}Q{at(mid, a + half * 1.25)} {at(r0, a)}Z" fill="{fill}" stroke="{stroke}" stroke-width=".35"/>'
        return body + (f'<path d="M{at(r0 + 1, a)}L{at(r1 - 2, a)}" stroke="{lines}" stroke-width=".4" stroke-linecap="round"/>' if lines else "")
    return draw


def puff(rng, x, y, r):
    """One popped foxnut: a lumpy cream ball with a shaded side and a few brown flecks."""
    phase, bumps = rng.random() * 6.28, rng.choice((4, 5, 6))
    edge = lambda k, dx=0, dy=0: " ".join(f"{x + dx + r * k * (1 + .075 * math.sin(bumps * t + phase) + .04 * math.sin(2 * t - phase)) * math.cos(t):.2f},{y + dy + r * k * (1 + .075 * math.sin(bumps * t + phase) + .04 * math.sin(2 * t - phase)) * math.sin(t):.2f}" for t in (i * math.tau / 40 for i in range(40)))
    flecks = "".join(f'<ellipse transform="translate({x + math.cos(t) * r * d:.2f} {y + math.sin(t) * r * d:.2f}) rotate({rng.randrange(180)})" rx="{r * rng.uniform(.05, .13):.2f}" ry="{r * .045:.2f}" fill="#a9602f"/>'
                     for t, d in ((rng.random() * 6.28, .15 + rng.random() * .6) for _ in range(6)))
    return (f'<polygon points="{edge(1.07, 0, r * .1)}" fill="{PLUM}" opacity=".32"/><polygon points="{edge(1)}" fill="#e9b877"/><polygon points="{edge(.86, -r * .1, -r * .12)}" fill="#fbe0b4"/>'
            f'<polygon points="{edge(.56, -r * .24, -r * .28)}" fill="#fff6e6"/>{flecks}')


def chilli(x, y, turn, size=1.0):
    return (f'<g transform="translate({x} {y}) rotate({turn}) scale({size})"><path d="M0 0C9-5 21-4 31 6C22 3 11 6 2 6C-2 6-3 2 0 0Z" fill="#8f1410"/><path d="M1 .6C9-3.6 19-3.2 27 3.2C18 .4 9 2.6 2 3.4Z" fill="#e8402a"/>'
            f'<path d="M1.4 5.6C-1.5 6.2-3.2 4.8-3 2.4C-2.7-.2-.6-1.2 1.2-.6C.2 1.2.4 3.6 1.4 5.6Z" fill="{LEAF}"/><path d="M-2.6 2.2C-5 2-6.4.4-7.2-2" fill="none" stroke="{LEAF}" stroke-width="1.3" stroke-linecap="round"/></g>')


def border(w, h, band):
    """A Mithila-style border: double lines, with leaf pairs and dots between them."""
    out = [f'<rect x="{m}" y="{m}" width="{w - 2 * m}" height="{h - 2 * m}" fill="none" stroke="{colour}" stroke-width="{t}"/>' for m, colour, t in ((3.2, CREAM, .5), (4.2, CREAM, .3), (3.2 + band, CREAM, .3), (4.2 + band, GOLD, .7))]
    middle = 3.7 + band / 2

    def run(length, spot):
        count = round((length - 2 * middle) / 8)
        for i in range(count + 1):
            out.append(spot(middle + i * (length - 2 * middle) / count))
    leaf = lambda x, y, turn: f'<g transform="translate({x:.2f} {y:.2f}) rotate({turn})"><path d="M0-1.9C1.9-1.2 2.7 0 3.1 0C2.7 0 1.9 1.2 0 1.9C-1.9 1.2-2.7 0-3.1 0C-2.7 0-1.9-1.2 0-1.9Z" fill="{GOLD}"/><path d="M-2.3 0H2.3" stroke="{CHILLI}" stroke-width=".3"/><path d="M-1 -.9V.9M0-1.2V1.2M1-.9V.9" stroke="{CHILLI}" stroke-width=".22"/></g>'
    for y in (middle, h - middle):
        run(w, lambda x, y=y: leaf(x, y, 0))
    for x in (middle, w - middle):
        run(h, lambda y, x=x: leaf(x, y, 90))
    return "".join(out)


def pouch(s):
    rng, w, h = random.Random(7), 130, 180
    leaf = (f'<g transform="translate(65 104)"><circle r="45.5" fill="{PLUM}" opacity=".28" cy="1.6"/><circle r="45" fill="{LEAF_DARK}"/>' + ring(38.5, 44, 44, petal(GOLD))
            + f'<circle r="38" fill="{LEAF}"/><circle r="38" fill="none" stroke="{CREAM}" stroke-width=".5"/>' + ring(24, 37, 24, petal("#2a8a70", CREAM, CREAM))
            + ring(13, 27, 16, petal(LEAF_DARK, GOLD, GOLD)) + "</g>")
    spots = []
    for _ in range(4000):                       # pack the pile without letting any two sit on the same place
        r, a, d = rng.uniform(5.2, 7.6), rng.random() * 6.28, 25 * math.sqrt(rng.random())
        x, y = 65 + d * math.cos(a) * 1.08, 106 + d * math.sin(a) * .86
        if all(math.hypot(x - X, y - Y) > (r + R) * .74 for X, Y, R in spots):
            spots.append((x, y, r))
    loose = [(22, 74, 5.4), (109, 79, 4.8), (20, 131, 4.6), (111, 131, 5.6)]
    pile = "".join(puff(rng, *p) for p in [*loose, *sorted(spots, key=lambda p: p[1])])
    front = (f'<svg viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="{CHILLI}"/>{border(w, h, 6)}{leaf}{pile}{chilli(80, 128, 14, 1.05)}{chilli(48, 136, 172, .95)}'
             + (veg_mark(w - 24, 15.5, 8, s["mark"]) if s["mark"] else "") + "</svg>"
             + put("brand", s["brand"].replace(" ", "\n"), 16, 13) + put("name", s["name"], 16, 153.5) + put("kind", s["kind"], 16, 161.5) + put("claim", s["claims"], 16, 57.5) + put("qty", s["qty"], 82.5, 161.4))
    line = 'stroke="#3b0f1c" stroke-width=".25"'
    rows = [s["columns"], *s["nutrition"]]
    top, step = 47.5, 4.35
    bars, x = "", 96.0
    while x < 119:
        bar = rng.choice((.3, .3, .6, .9))
        bars += f'<rect x="{x:.2f}" y="138" width="{bar}" height="15" fill="{PLUM}"/>'
        x += bar + rng.choice((.35, .35, .7))
    table = f'<rect x="9" y="{top - 6}" width="69" height="{6 + step * len(rows) + 1.2}" fill="#fff" {line}/><path d="M9 {top + step}H78" {line}/>' + "".join(f'<path d="M9 {top + step * (i + 1):.2f}H78" stroke="#3b0f1c" stroke-width=".1"/>' for i in range(1, len(rows)))
    back = (f'<svg viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#fffaf1"/><rect y="{h - 12}" width="{w}" height="12" fill="{CHILLI}"/>' + "".join(f'<path transform="translate({4 + i * 7.65:.2f} {h - 6})" d="M0-2.4C2-1.4 3 0 3.3 0C3 0 2 1.4 0 2.4C-2 1.4-3 0-3.3 0C-3 0-2-1.4 0-2.4Z" fill="{GOLD}"/>' for i in range(17))
            + f'{table}<rect x="92" y="135" width="30" height="21" fill="#fff"/>{bars}</svg>'
            + put("small", s["ingredients"], 9, 9, 112) + put("small strong", s["allergens"], 9, 28, 112) + put("small strong", s["nutrition_head"], 11, top - 4.9)
            + "".join(put("small" + (" strong" if i == 0 else ""), cell, cx, top + .55 + i * step) for i, row in enumerate(rows) for cell, cx in zip(row, (11, 41, 55)))
            + put("small", s["serving"], 9, top + step * len(rows) + 3) + put("small", s["maker"], 83, 41.5, 40) + put("small", s["licence"], 83, 66, 40)
            + put("large", s["care"], 9, 107, 112) + put("large strong", s["mrp"], 9, 126, 112) + put("small", s["usp"], 9, 134, 60) + put("small", s["batch"], 9, 142, 60)
            + put("small", s["mfg"], 9, 149, 60) + put("large strong", s["exp"], 9, 156, 80))
    css = (f".p0{{background:{CHILLI};box-shadow:2px 0 0 {CHILLI}}}.p1{{background:#fffaf1}}.brand{{font:800 60pt/.78 Anek;letter-spacing:-.03em;color:{CREAM}}}.name{{font:750 15.5pt/1.1 Figtree;color:{CREAM}}}.kind,.claim{{font:560 10.5pt/1.2 Figtree;color:{CREAM}}}.claim{{color:{GOLD};font-weight:700}}"
           f".qty{{font:750 11.5pt/1.2 Figtree;color:{CREAM};white-space:nowrap}}.small,.large{{color:{PLUM};font:480 6.9pt/1.32 Figtree}}.large{{font-size:11.3pt;line-height:1.25}}.strong{{font-weight:760}}")
    return pdf((front, back), (w, h), css)


# ---------- the imported bottle ----------

def bottle(s):
    w, h = 90, 150
    steel = '<linearGradient id="s" x1="0" x2="1"><stop offset="0" stop-color="#8fa3ad"/><stop offset=".18" stop-color="#eef4f6"/><stop offset=".42" stop-color="#c3d0d6"/><stop offset=".75" stop-color="#7d929d"/><stop offset="1" stop-color="#b4c3ca"/></linearGradient>'
    paint = '<linearGradient id="p" x1="0" x2="1"><stop offset="0" stop-color="#e88a5c"/><stop offset=".2" stop-color="#ffc19c"/><stop offset=".5" stop-color="#f29a6c"/><stop offset="1" stop-color="#b9572c"/></linearGradient>'
    front = (f'<svg viewBox="0 0 {w} {h}"><defs>{steel}{paint}</defs><rect width="{w}" height="{h}" fill="#1d3f58"/><circle cx="58" cy="84" r="46" fill="#285572"/>'
             '<ellipse cx="60" cy="131" rx="22" ry="2.4" fill="#122a3c"/><path d="M53 41h14v7H53z" fill="url(#s)"/><rect x="51.5" y="30" width="17" height="12.5" rx="2" fill="#16303f"/><path d="M53 48c-6 3-9 7-9 14v64c0 3 2 5 5 5h22c3 0 5-2 5-5V62c0-7-3-11-9-14z" fill="url(#p)"/><path d="M44 119h32v7c0 3-2 5-5 5H49c-3 0-5-2-5-5z" fill="url(#s)"/></svg>'
             + put("brand", s["brand"], 8, 8) + put("name", s["name"].replace(" ", "\n"), 8, 58, 34) + put("kind", s["kind"].replace("drinks ", "drinks\n"), 8, 80, 34) + put("qty", s["qty"], 8, 138))
    back = (f'<svg viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#f4f7f8"/><rect width="{w}" height="30" fill="#1d3f58"/><path d="M8 66H82M8 104H82" stroke="#1d3f58" stroke-width=".25"/></svg>'
            + put("brand", s["brand"], 8, 8) + put("small", s["maker"], 8, 43, 74) + put("large", s["care"], 8, 71, 74) + put("large strong", s["mrp"], 8, 109, 74) + put("small", s["mfg"], 8, 124, 74))
    css = (".p0{background:#1d3f58;box-shadow:2px 0 0 #1d3f58}.p1{background:#f4f7f8}.brand{font:620 25pt/1 Figtree;letter-spacing:-.045em;color:#fff}.name{font:640 15pt/1.12 Figtree;color:#fff;letter-spacing:-.01em}.kind{font:480 9pt/1.3 Figtree;color:#d4e3ec}.qty{font:640 11pt/1.2 Figtree;color:#fff}"
           ".small,.large{color:#16303f;font:480 7.4pt/1.35 Figtree}.large{font-size:10.5pt;line-height:1.3}.strong{font-weight:700}")
    return pdf((front, back), (w, h), css)
