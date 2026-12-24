"""Writes the built-in samples. Run again after changing art.py, make_labels.py or the reader. Needs Chrome.

The labels are fictional. Readings of the PDF samples are saved from the label's own text, so the samples work without an AI key.
The blurry photo is read for real, with the offline reader.
"""
import base64
import io
import json
import pathlib
import sys

import numpy as np
from PIL import Image, ImageFilter

ROOT = pathlib.Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
import art  # noqa: E402
import make_labels as L  # noqa: E402
from app import read  # noqa: E402
from run import truth  # noqa: E402

EGG = L.SNACK["ingredients"].replace("Turmeric.", "Egg white powder, Turmeric.")
BROKEN = {**L.SNACK, "ingredients": EGG, "usp": "Unit sale price: Rs. 1.20 per g", "exp": ""}
FIXED = {**L.SNACK, "ingredients": EGG, "allergens": "Contains Milk, Egg.", "mark": "brown"}
SAMPLES = [
    ("snack-with-mistakes", "Snack pouch with mistakes", "Start here: the veg mark, price and dates need work", BROKEN, art.pouch, "pouch", {}),
    ("snack-corrected", "The same pouch, corrected", "Use it as the corrected label to see what changed", FIXED, art.pouch, "pouch", {}),
    ("imported-bottle", "Imported steel bottle", "Not food: two mistakes to find", L.BOTTLE, art.bottle, "bottle", {"category": "other", "shape": "other", "imported": True}),
]


def blurry(pdf):
    """The back panel as a hurried phone photo: tilted, soft and dim."""
    import pymupdf
    page = pymupdf.open(stream=pdf)[1].get_pixmap(dpi=110)
    im = Image.frombytes("RGB", (page.width, page.height), page.samples)
    im = im.rotate(4, expand=True, fillcolor=(96, 92, 88), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(2.4))
    light = np.linspace(.95, .55, im.width)[None, :, None]
    noise = np.random.default_rng(1).normal(0, 5, (im.height, im.width, 1))
    return Image.fromarray(np.clip(np.asarray(im) * light + noise, 0, 255).astype("uint8"))


def main():
    out, index = ROOT / "samples", []
    for key, title, note, spec, draw, layout, pack in SAMPLES:
        pdf = draw(spec)
        (out / f"{key}.pdf").write_bytes(pdf)
        got = read.name_fields(read.load([(key, pdf)]), lambda sides, marks: truth(spec))
        save(out, index, key, title, note, f"{key}.pdf", {**L.PACKS[layout], **pack}, got, True)
    buffer = io.BytesIO()
    blurry(art.pouch(L.SNACK)).save(buffer, "JPEG", quality=70)
    (out / "blurry-photo.jpg").write_bytes(buffer.getvalue())
    got = read.name_fields(read.load([("photo", buffer.getvalue())]), lambda sides, marks: None)
    save(out, index, "blurry-photo", "Blurry phone photo", "See what happens when we cannot read a label", "blurry-photo.jpg", {**L.PACKS["pouch"], "all_sides": False}, got, False)
    (out / "index.json").write_text(json.dumps(index, indent=1))


def save(out, index, key, title, note, file, pack, reading, saved):
    (out / f"{key}.json").write_text(json.dumps({"title": title, "file": file, "pack": pack, "saved": saved, "reading": reading}))
    picture = Image.open(io.BytesIO(base64.b64decode(reading["sides"][0]["image"].split(",")[1])))
    picture.thumbnail((240, 240))
    picture.save(out / f"{key}-small.jpg", quality=82)
    index.append({"key": key, "title": title, "note": note})


if __name__ == "__main__":
    main()
