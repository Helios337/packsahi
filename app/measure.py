"""Measurements from pixels: printed letter height, clear space, and the veg or non-veg mark."""
import re

import cv2
import numpy as np


def ink(gray, box):
    """Mask of printed ink in a box, whether the print is dark on light or light on dark."""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    crop = gray[max(0, y0):y1 + 1, max(0, x0):x1 + 1]
    if crop.shape[0] < 3 or crop.shape[1] < 3:
        return None
    background = np.median(np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]]))
    most = max(background - crop.min(), crop.max() - background)
    # one answer for each of the 256 greys, because a DRAFT across the page makes the box as large as the page
    return cv2.LUT(crop, (abs(np.arange(256) - background) > .4 * most).astype(np.uint8)) if most > 40 else None


def letters(gray, box):
    """Heights in pixels of the separate shapes in a box."""
    mask = ink(gray, box)
    if mask is None:
        return []
    heights = cv2.connectedComponentsWithStats(mask, connectivity=8)[2][1:, cv2.CC_STAT_HEIGHT]
    return [h for h in heights if h > .5 * heights.max()] if len(heights) else []


def letter_height(gray, words, live):
    """Printed height of capitals and numbers. Measured from ink, because font size overstates it."""
    clean = [(re.sub(r"[^\w]", "", w[0]), w[1:5]) for w in words]
    plain = [box for t, box in clean if re.fullmatch(r"[A-IK-PR-Z0-9]+", t)]   # J and Q can drop below the line
    pick = plain or [box for t, box in clean if t[:1].isupper() or t[:1].isdigit()]
    pick = pick[::max(1, len(pick) // 12)]
    sizes = [np.median(h) if plain else max(h) for box in pick if len(h := letters(gray, box))]
    # Live text is exact, so report the smallest print. OCR boxes are rough, so report the middle.
    return float(np.percentile(sizes, 10 if live else 50)) if sizes else None


def tight(gray, box):
    mask = ink(gray, box)
    if mask is None:
        return box
    ys, xs = np.flatnonzero(mask.any(1)), np.flatnonzero(mask.any(0))
    x0, y0 = max(0, int(round(box[0]))), max(0, int(round(box[1])))
    return [x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1]


def union(boxes):
    b = np.array(boxes, float)
    return [*b[:, :2].min(0), *b[:, 2:].max(0)]


def clear_space(gray, mine, others, reach):
    """Pixels free above, below, left and right of the declaration. None when nothing is within reach."""
    x0, y0, x1, y1 = union([tight(gray, w[1:5]) for w in mine])
    gaps = [None] * 4
    for w in others:
        if w[1] > x1 + reach or w[3] < x0 - reach or w[2] > y1 + reach or w[4] < y0 - reach:
            continue
        a0, b0, a1, b1 = tight(gray, w[1:5])
        if a0 < x1 and a1 > x0:
            i, gap = (0, y0 - b1) if b1 <= (y0 + y1) / 2 else (1, b0 - y1)
        elif b0 < y1 and b1 > y0:
            i, gap = (2, x0 - a1) if a1 <= (x0 + x1) / 2 else (3, a0 - x1)
        else:
            continue
        gaps[i] = max(0, gap) if gaps[i] is None else min(gaps[i], max(0, gap))
    return gaps


def drop_specks(mask):
    """Paper grain leaves millions of specks and pinholes, and searching all those takes hours. A mark of 14 pixels or more has no part this small."""
    for y in range(0, len(mask), 500):
        strip = mask[y:y + 500]
        for paint, reach in ((0, 8), (255, 4)):           # specks, then pinholes
            _, spot, box, _ = cv2.connectedComponentsWithStats(strip ^ paint, connectivity=reach)
            at, size = box[:, :2], box[:, 2:4]
            small = ((size - 1).prod(1) < 16) & (at > 0).all(1) & (at + size < strip.shape[::-1]).all(1)      # one at the edge may go on in the next strip
            strip[small[spot]] = paint


def find_veg_mark(rgb):
    """Look for a square outline with a filled green circle or brown triangle inside: (colour, box in pixels) or None."""
    best = None
    for colour, low, high in (("green", (35, 70, 40), (90, 255, 220)), ("brown", (0, 70, 30), (22, 255, 190))):
        # in strips, because a second copy of a whole page in other colours takes up to 120 MB
        mask = np.concatenate([cv2.inRange(cv2.cvtColor(rgb[y:y + 500], cv2.COLOR_RGB2HSV), low, high) for y in range(0, len(rgb), 500)])
        if np.count_nonzero(mask[:, 1:] > mask[:, :-1]) > 50_000:
            drop_specks(mask)
        contours, tree = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        for i, outer in enumerate(contours):
            x, y, w, h = cv2.boundingRect(outer)
            if min(w, h) < 14 or not .8 < w / h < 1.25 or cv2.contourArea(outer) < .8 * w * h:
                continue
            hole = tree[0][i][2]                             # the white space inside the square outline
            while hole != -1 and cv2.contourArea(contours[hole]) < .4 * w * h:
                hole = tree[0][hole][0]
            shape = tree[0][hole][2] if hole != -1 else -1   # the filled shape inside that space
            while shape != -1:
                c = contours[shape]
                area, (a, b, cw, ch) = cv2.contourArea(c), cv2.boundingRect(c)
                centred = abs(a + cw / 2 - x - w / 2) < .15 * w and abs(b + ch / 2 - y - h / 2) < .2 * h
                fill = area / max(1, cw * ch)                # circle fills 0.79 of its box, triangle 0.5
                if centred and .08 < area / (w * h) < .6 and (.7 < fill < .87 if colour == "green" else .38 < fill < .62):
                    if best is None or w * h > best[2]:
                        best = (colour, [x, y, x + w, y + h], w * h)
                shape = tree[0][shape][0]
    return best[:2] if best else None
