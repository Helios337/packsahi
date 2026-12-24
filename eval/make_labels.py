"""Draws fictional labels with live text. Used for the built-in samples and for the planted-error test.

Every brand, address, number and email here is invented.
"""
import copy
import math
import re

import pymupdf

MM = 72 / 25.4
CSS = pymupdf.css_for_pymupdf_font("figo", name="figo", archive=(ARCHIVE := pymupdf.Archive())) + "* {font-family: figo; margin: 0; padding: 0; line-height: 1.18;}"
GREEN, BROWN = (0, .5, .15), (.48, .24, .08)

SNACK = {
    "brand": "Tikkar Tales", "name": "Roasted Makhana, Peri Peri", "kind": "Seasoned foxnut snack", "claims": "Roasted, not fried",
    "qty": "Net Quantity: 80 g", "mrp": "MRP Rs. 120.00 (inclusive of all taxes)", "usp": "Unit sale price: Rs. 1.50 per g",
    "batch": "Batch No.: TM-2611A", "mfg": "Date of manufacture: 04/11/26", "exp": "Use by: 03/05/27", "best": "",
    "ingredients": "Ingredients: Foxnut (Makhana) (78%), Palmolein oil, Peri peri seasoning (Salt, Sugar, Milk solids, Chilli powder, Garlic powder, "
                   "Acidity regulator (INS 330), Flavour enhancer (INS 627)), Turmeric.",
    "allergens": "Contains Milk.",
    "nutrition": [("Energy (kcal)", "446", "6.7%"), ("Protein (g)", "9.0", ""), ("Carbohydrate (g)", "68.0", ""), ("Total sugars (g)", "3.1", ""), ("Added sugars (g)", "2.4", "1.4%"),
                  ("Total fat (g)", "15.3", "6.9%"), ("Saturated fat (g)", "6.8", "9.3%"), ("Trans fat (g)", "0.0", "0%"), ("Cholesterol (mg)", "1.0", ""), ("Sodium (mg)", "610", "9.2%")],
    "nutrition_head": "Nutritional information (approximate values)", "columns": ("", "Per 100 g", "% RDA per serving"), "serving": "Serving size: 30 g. Servings per pack: 2.7",
    "maker": "Manufactured by: Tikkar Tales Foods Pvt. Ltd., Plot 14, Bela Industrial Area, Darbhanga, Bihar - 846004",
    "care": "Consumer care: The Manager, at the address above. Phone: 1800 000 1234. Email: care@tikkartales.example",
    "licence": "Lic. No. 10426999000123", "mark": "green", "mark_mm": 8, "size": 11, "small": 6.4, "gap": 4,
}

COOKIE = {
    **SNACK, "brand": "Oven & Oak", "name": "Butter Jeera Cookies", "kind": "Cookies with cumin", "claims": "Baked in small batches",
    "qty": "Net Wt.: 200 g", "mrp": "M.R.P. ₹ 90.00 (incl. of all taxes)", "usp": "USP ₹ 0.45/g", "batch": "Lot No. OC4471", "mfg": "Pkd. on: 12 NOV 2026", "exp": "Expiry date: 11 MAY 2027",
    "ingredients": "INGREDIENTS: Refined wheat flour (Maida) (52%), Butter (18%), Sugar, Cumin seeds (2%), Raising agents (INS 500(ii), INS 503(ii)), Iodised salt, Emulsifier (Soya lecithin, INS 322(i)).",
    "allergens": "CONTAINS: Wheat, Milk, Soy. May contain Nuts.",
    "nutrition": [("Energy (kcal)", "489", "4.9%"), ("Protein (g)", "6.4", ""), ("Carbohydrate (g)", "66.0", ""), ("Total sugars (g)", "22.0", ""), ("Added sugars (g)", "21.0", "8.4%"),
                  ("Total fat (g)", "22.1", "6.6%"), ("Saturated fat (g)", "11.2", "10.2%"), ("Trans fat (g)", "0.1", "1%"), ("Cholesterol (mg)", "38", ""), ("Sodium (mg)", "310", "3.1%")],
    "columns": ("Nutrients", "Per 100 g", "% RDA*/serve"), "serving": "Serve size 20 g (2 cookies). No. of servings: 10. *Recommended dietary allowance for an average adult",
    "maker": "Marketed by: Oven & Oak Bakers LLP, 22 Mill Road, Coimbatore, Tamil Nadu 641001\nMfd. by: Kovai Biscuit Works, SF 118, Avinashi Road, Coimbatore, Tamil Nadu 641062",
    "care": "Customer care: Oven & Oak Bakers LLP, 22 Mill Road, Coimbatore 641001. Tel: 0422 4000123, hello@ovenandoak.example", "licence": "FSSAI Lic. No. 12426999000456",
}

DRINK = {
    **SNACK, "brand": "Sherbet Lane", "name": "Kokum Drink Concentrate", "kind": "Fruit drink concentrate", "claims": "",
    "qty": "Net Volume 750 ml", "mrp": "Maximum Retail Price Rs. 260/- (Inclusive of all taxes)", "usp": "Unit Price: Rs. 0.35 per ml", "batch": "B. No. 77K-09", "mfg": "Mfg. Date: 09/2026", "exp": "Exp. Date: 08/2027",
    "ingredients": "List of Ingredients: Water, Sugar, Kokum fruit extract (22%), Rock salt, Cumin extract, Acidity regulator (Citric acid, INS 330), Preservative (Sodium benzoate, INS 211).", "allergens": "",
    "nutrition": [("Energy (kcal)", "198", "3%"), ("Protein (g)", "0.2", ""), ("Carbohydrate (g)", "49.2", ""), ("Total sugars (g)", "47.0", ""), ("Added sugars (g)", "44.0", "26%"), ("Total fat (g)", "0", "0%"), ("Sodium (mg)", "240", "4%")],
    "columns": ("", "Per 100 ml", "%RDA per serve"), "serving": "Serving size 30 ml. Number of servings per pack 25",
    "maker": "Packed & Marketed by Sherbet Lane Beverages, 9 Dockyard Lane, Ratnagiri, Maharashtra - 415612",
    "care": "For complaints contact: Consumer cell, Sherbet Lane Beverages, 9 Dockyard Lane, Ratnagiri - 415612. Ph: +91 98000 00321, support@sherbetlane.example", "licence": "fssai Lic No: 21526999000789",
}

BOTTLE = {
    **SNACK, "brand": "Norrvik", "name": "Insulated Steel Bottle", "kind": "Keeps drinks hot or cold", "claims": "", "qty": "Net Quantity: 1 unit", "mrp": "MRP Rs. 899.00 (inclusive of all taxes)", "usp": "", "batch": "",
    "mfg": "Month and year of manufacture: 08/2026", "exp": "", "ingredients": "", "allergens": "", "nutrition": [], "serving": "", "licence": "", "mark": "",
    "maker": "Imported by: Norrvik Homeware India Pvt. Ltd., 5th Floor, 81 Residency Road, Bengaluru, Karnataka - 560025",
    "care": "Consumer care: Norrvik Homeware India Pvt. Ltd., at the address above. Phone: 1800 000 5678. Email: help@norrvik.example",
}

# back panel: page mm, colours (paper, ink), and where each block goes as (x, y, width) in mm
LAYOUTS = {
    "pouch": {"size": (130, 180), "front": ((.93, .33, .13), (1, 1, 1)), "back": ((1, 1, 1), (.1, .1, .12)), "blocks": {
        "ingredients": (8, 9, 114), "allergens": (8, 27, 114), "nutrition": (8, 35, 66), "maker": (80, 36, 42), "licence": (80, 62, 42), "care": (8, 90, 114),
        "mrp": (8, 116, 114), "usp": (8, 124, 114), "batch": (8, 134, 55), "mfg": (8, 142, 60), "exp": (8, 150, 60), "best": (8, 160, 100)}},
    "carton": {"size": (110, 190), "front": ((.12, .24, .36), (.98, .92, .8)), "back": ((.12, .24, .36), (1, 1, 1)), "blocks": {
        "mrp": (7, 8, 96), "usp": (7, 16, 50), "batch": (7, 23, 50), "mfg": (7, 30, 50), "exp": (7, 37, 80), "best": (7, 46, 80), "nutrition": (7, 54, 80), "ingredients": (7, 112, 96),
        "allergens": (7, 131, 96), "maker": (7, 139, 96), "care": (7, 156, 96), "licence": (7, 181, 60)}},
    "bottle": {"size": (90, 150), "front": ((.96, .95, .97), (.42, .08, .24)), "back": ((.96, .95, .97), (.2, .05, .12)), "blocks": {
        "ingredients": (6, 7, 78), "allergens": (6, 24, 78), "nutrition": (6, 31, 60), "licence": (6, 72, 50), "maker": (6, 78, 78), "care": (6, 90, 78), "mrp": (6, 114, 78), "usp": (6, 126, 50),
        "batch": (6, 131, 40), "mfg": (6, 136, 40), "exp": (6, 141, 60), "best": (6, 141, 78)}},
}
CARE_SIZE = ("mrp", "exp", "care")      # letter height set by Legal Metrology, so printed larger


def write(page, x, y, w, text, size, ink, bold=False, centre=False):
    if not text:
        return
    colour = "#%02x%02x%02x" % tuple(int(c * 255) for c in ink)
    html = f'<p style="font-size:{size}pt;color:{colour};text-align:{"center" if centre else "left"}">{"<b>" if bold else ""}{text.replace("&", "&amp;").replace(chr(10), "<br>")}{"</b>" if bold else ""}</p>'
    spare, _ = page.insert_htmlbox(pymupdf.Rect(x * MM, y * MM, (x + w) * MM, page.rect.height), html, css=CSS, archive=ARCHIVE, scale_low=1)
    assert spare >= 0, f"does not fit: {text[:40]}"


def mark(page, x, y, size, colour):
    ink, line = (GREEN if colour == "green" else BROWN), size * .09
    page.draw_rect(pymupdf.Rect(x * MM, y * MM, (x + size) * MM, (y + size) * MM), fill=(1, 1, 1), color=None)
    page.draw_rect(pymupdf.Rect((x + line / 2) * MM, (y + line / 2) * MM, (x + size - line / 2) * MM, (y + size - line / 2) * MM), color=ink, width=line * MM)
    cx, cy, r = (x + size / 2) * MM, (y + size / 2) * MM, size * .27 * MM
    if colour == "green":
        page.draw_circle((cx, cy), r, color=None, fill=ink)
    else:
        page.draw_polyline([(cx, cy - r), (cx + r * 1.1, cy + r * .9), (cx - r * 1.1, cy + r * .9)], color=None, fill=ink, closePath=True)


def draw(spec, layout="pouch"):
    """Returns PDF bytes with a front page and a back page at true size."""
    plan, doc = LAYOUTS[layout], pymupdf.open()
    w, h = plan["size"]
    paper, ink = plan["front"]
    page = doc.new_page(width=w * MM, height=h * MM)
    page.draw_rect(page.rect, fill=paper, color=None)
    write(page, 8, h * .10, w - 16, spec["brand"], 30, ink, True)
    write(page, 8, h * .28, w - 16, spec["name"], 15, ink, True)
    write(page, 8, h * .28 + 14, w - 16, spec["kind"], 10, ink)
    # a plain pattern of rounds stands in for product art
    for i in range(38):
        a, d = i * 2.4, 2.7 * math.sqrt(i) + 1
        page.draw_circle(((w / 2 + d * 1.5 * math.cos(a)) * MM, (h * .62 + d * math.sin(a)) * MM), (2 + i % 3) * MM, color=None, fill=tuple(p + (k - p) * (.55 + .12 * (i % 4)) for p, k in zip(paper, ink)))
    write(page, 8, h * .80, w - 16, spec["claims"], 11, ink)
    if spec["mark"]:
        mark(page, w - 10 - spec["mark_mm"], h * .045, spec["mark_mm"], spec["mark"])
    write(page, 8, h * .90, w - 16, spec["qty"], spec.get("qty_size", 13), ink, True)
    if spec["qty"] and spec["gap"] < 4:
        write(page, 8, h * .90 - 2.3, w - 16, "Best enjoyed fresh with evening chai", 8, ink)

    paper, ink = plan["back"]
    page = doc.new_page(width=w * MM, height=h * MM)
    page.draw_rect(page.rect, fill=paper, color=None)
    for key, (x, y, bw) in plan["blocks"].items():
        if key != "nutrition":
            write(page, x, y, bw, spec[key], spec.get(key + "_size", spec["size"] if key in CARE_SIZE else spec["small"]), ink, key in ("mrp", "exp"))
        elif spec["nutrition"]:
            write(page, x, y, bw + 30, spec["nutrition_head"], spec["small"], ink, True)
            rows = [spec["columns"], *spec["nutrition"]]
            for i, row in enumerate(rows):
                for cell, cx, cw in zip(row, (0, bw * .48, bw * .7), (bw * .5, bw * .22, bw * .5)):
                    write(page, x + cx, y + 4 + i * 3.4, cw, cell, spec["small"], ink)
            write(page, x, y + 5 + len(rows) * 3.4, bw + 12, spec["serving"], spec["small"], ink)
    doc.subset_fonts()
    data = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return data


def change(**kw):
    return lambda s: {**s, **kw}


def swap(key, old, new):
    def edit(s):
        assert old in s[key], (key, old)
        return {**s, key: s[key].replace(old, new)}
    return edit


def add_ingredient(text):
    return lambda s: {**s, "ingredients": s["ingredients"].rstrip(".") + f", {text}."}


def drop_nutrient(name):
    return lambda s: {**s, "nutrition": [r for r in s["nutrition"] if not r[0].lower().startswith(name)]}


def energy_off(s):
    s = copy.deepcopy(s)
    name, value, share = s["nutrition"][0]
    s["nutrition"][0] = (name, re.sub(r"\d+", lambda m: str(round(int(m[0]) * .6)), value, count=1), share)
    return s


def wrong_price(s):
    return {**s, "usp": re.sub(r"\d+\.\d+", lambda m: f"{float(m[0]) + .2:.2f}", s["usp"])}


# (what we planted, how, the rule that must notice)
ERRORS = [
    ("no MRP", change(mrp=""), "lm-mrp"), ("MRP without 'all taxes'", lambda s: {**s, "mrp": re.sub(r"\s*\(?\s*incl.*$", "", s["mrp"], flags=re.I)}, "lm-mrp"),
    ("wrong unit price", wrong_price, "lm-unit-price"), ("no unit price", change(usp=""), "lm-unit-price"),
    ("no net quantity", change(qty=""), "lm-quantity"), ("vague net quantity", lambda s: {**s, "qty": s["qty"] + " approx."}, "lm-quantity"),
    ("no consumer care", change(care=""), "lm-care"), ("consumer care without email", lambda s: {**s, "care": s["care"].rsplit(" ", 1)[0].replace("Email:", "").rstrip(" ,")}, "lm-care"),
    ("MRP letters too small", change(mrp_size=4.5), "lm-height"), ("print too close to net quantity", change(gap=0), "lm-space"),
    ("no ingredient list", change(ingredients=""), "fs-ingredients"), ("oil not named", add_ingredient("Edible vegetable oil"), "fs-ingredients"),
    ("no nutrition table", change(nutrition=[], nutrition_head="", serving=""), "fs-nutrition"), ("added sugars missing", drop_nutrient("added sugar"), "fs-nutrition"),
    ("no %RDA", change(columns=("", "Per 100 g", ""), serving="Serving size: 30 g. Servings per pack: 2"), "fs-nutrition"), ("energy does not add up", energy_off, "fs-nutrition"),
    ("no veg mark", change(mark=""), "fs-veg"), ("green mark with egg", add_ingredient("Egg powder"), "fs-veg"), ("veg mark too small", change(mark_mm=4), "fs-veg"),
    ("additive without a class", add_ingredient("INS 202"), "fs-additives"), ("class without an additive", add_ingredient("Stabilizer"), "fs-additives"),
    ("no maker address", change(maker=""), "fs-maker"), ("no 'Manufactured by' words", lambda s: {**s, "maker": s["maker"].split("\n")[0].split("by", 1)[1].strip(": ")}, "fs-maker"),
    ("no licence number", change(licence=""), "fs-licence"), ("13-digit licence", lambda s: {**s, "licence": s["licence"][:-1]}, "fs-licence"),
    ("no batch number", change(batch=""), "fs-batch"), ("no expiry date", change(exp=""), "fs-dates"),
    ("only 'Best before'", change(exp="", best="Best before six months from manufacture"), "fs-dates"), ("no manufacture date", change(mfg=""), "fs-dates"),
    ("allergen left out", add_ingredient("Barley flour"), "fs-allergens"), ("no allergen line", lambda s: {**s, **add_ingredient("Wheat fibre")(s), "allergens": ""}, "fs-allergens"),
    ("ingredient letters too small", change(ingredients_size=3.2), "fs-height"),
    ("'No added sugar' with sugar", change(claims="No added sugar"), "fs-claims"),
]
PRODUCTS = {"pouch": SNACK, "carton": COOKIE, "bottle": DRINK}
PACKS = {name: {"category": "food", "shape": "pouch", "height": LAYOUTS[name]["size"][1], "width": LAYOUTS[name]["size"][0]} for name in LAYOUTS}

# Kept apart until the first full run, which found two faults in the checker. Those are fixed, so it now counts as seen.
GRANOLA = {
    **SNACK, "brand": "Hill & Husk", "name": "Honey Almond Granola", "kind": "Breakfast cereal with oats and almonds", "claims": "Good source of fibre",
    "qty": "NET CONTENTS 400 g", "mrp": "Max. Retail Price: Rs 349.00 incl. of all taxes", "usp": "Unit Sale Price Rs 0.87 / g", "batch": "Code No. HH/1126/7", "mfg": "Date of Packing: NOV 2026", "exp": "USE BY DATE: AUG 2027",
    "ingredients": "Ingredients - Rolled oats (55%), Honey (14%), Almonds (10%), Jaggery, Rice bran oil, Puffed amaranth, Whey powder, Antioxidant (INS 307b), Natural colour (INS 160a(ii)).",
    "allergens": "Allergen information: Contains Oats, Nuts and Milk", "nutrition_head": "NUTRITION FACTS",
    "nutrition": [("Energy kcal", "452", "9.0"), ("Protein g", "10.4", "-"), ("Carbohydrates g", "64.1", "-"), ("of which Total Sugars g", "20.5", "-"), ("Added Sugars g", "17.0", "13.6"), ("Total Fat g", "17.0", "10.1"),
                  ("Saturated Fatty Acids g", "3.1", "5.6"), ("Trans Fatty Acids g", "0", "0"), ("Cholesterol mg", "1", "-"), ("Sodium mg", "85", "1.7")],
    "columns": ("Typical values", "Per 100g", "%RDA / serve"), "serving": "Serve size: 40g. Approx. number of serves per pack: 10",
    "maker": "Mfg. & Mktd. by: Hill & Husk Pantry Private Limited, Khasra 210, Sidhbari, Dharamshala, Himachal Pradesh, PIN 176057",
    "care": "Customer Support: Hill & Husk Pantry Private Limited, Khasra 210, Sidhbari 176057. Call 98160 00456 or write to namaste@hillandhusk.example",
    "licence": "Licence No. 1062 6999 000 321",
}
LAYOUTS["tin"] = {"size": (120, 170), "front": ((.86, .78, .2), (.13, .12, .08)), "back": ((.13, .12, .08), (.96, .94, .86)), "blocks": {
    "licence": (7, 6, 60), "batch": (7, 12, 60), "mfg": (7, 17, 60), "exp": (7, 22, 80), "best": (7, 29, 80), "usp": (7, 35, 60), "mrp": (7, 41, 106), "care": (7, 50, 106), "maker": (7, 70, 106),
    "allergens": (7, 81, 106), "ingredients": (7, 88, 106), "nutrition": (7, 103, 80)}}
PACKS["tin"] = {"category": "food", "shape": "pouch", "height": 170, "width": 120}
PRODUCTS["tin"] = GRANOLA

# Written after the rules were finished and run once for the published numbers. Different wording and layout on purpose.
UNSEEN = {
    **SNACK, "brand": "Malwa Mornings", "name": "Instant Poha Mix", "kind": "Ready to cook flattened rice", "claims": "No artificial colours",
    "qty": "NET WT 250 g", "mrp": "MRP ₹75/- (incl. of all taxes)", "usp": "₹0.30 per g", "batch": "BATCH: K7-221", "mfg": "PACKED ON 14.11.2026", "exp": "EXPIRY 13.05.2027",
    "ingredients": "INGREDIENTS: Flattened rice (Poha) 71%, Roasted peanuts 9%, Refined sunflower oil, Sugar, Iodised salt, Curry leaves, Mustard seeds, Acidity regulator (Citric acid - 330), Turmeric powder.",
    "allergens": "ALLERGEN ADVICE: Contains Nut. May contain traces of Milk and Soy.", "nutrition_head": "Nutritional Facts (approx.)",
    "nutrition": [("Energy", "417 kcal", "10.4%"), ("Protein", "8.1 g", ""), ("Carbohydrate", "70.2 g", ""), ("Total Sugars", "6.3 g", ""), ("Added Sugars", "5.1 g", "5.1%"), ("Total Fat", "11.5 g", "8.6%"),
                  ("Saturated Fat", "1.6 g", "3.6%"), ("Trans Fat", "0 g", "0%"), ("Sodium", "780 mg", "19.5%")],
    "columns": ("Nutrient", "Per 100 g", "%RDA per serve"), "serving": "Serving size 50 g | Servings per pack 5",
    "maker": "Marketed by Malwa Mornings Foods LLP, 7 Sitamau Road, Mandsaur, Madhya Pradesh 458001",
    "care": "Customer Care Cell, Malwa Mornings Foods LLP, 7 Sitamau Road, Mandsaur 458001. Phone 07422 400 987. Email: seva@malwamornings.example",
    "licence": "FSSAI Lic. No.: 11426999000654",
}
LAYOUTS["sachet"] = {"size": (125, 165), "front": ((.98, .8, .25), (.35, .1, .05)), "back": ((.98, .96, .9), (.25, .1, .05)), "blocks": {
    "nutrition": (7, 7, 76), "maker": (7, 58, 110), "licence": (7, 66, 60), "allergens": (7, 72, 110), "ingredients": (7, 79, 110), "care": (7, 94, 110),
    "batch": (7, 116, 50), "mfg": (64, 116, 50), "exp": (7, 122, 100), "best": (7, 130, 100), "mrp": (7, 138, 110), "usp": (7, 147, 60)}}
PACKS["sachet"] = {"category": "food", "shape": "pouch", "height": 165, "width": 125}
