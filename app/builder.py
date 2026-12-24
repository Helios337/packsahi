"""Label text builder. Uses the checker's own rules, so what it writes is what the checker accepts. Unknown facts stay as blanks."""
import re

from pydantic import BaseModel, Field as F

from . import rules as R


class Product(BaseModel):
    pack: R.Pack
    name: str = F("", max_length=200)
    quantity: str = F("", max_length=60)
    mrp: str = F("", max_length=60)          # as people write it: 60, Rs 60/-, 1,200.00
    maker: str = F("", max_length=600)
    care: str = F("", max_length=600)
    licence: str = F("", max_length=40)
    country: str = F("", max_length=80)
    ingredients: str = F("", max_length=5000)
    nutrition: dict[str, float] = {}         # per 100 g or 100 ml, keyed like rules.NUTRIENTS
    serving: float | None = F(None, gt=0, le=5000)


def build(p):
    food, blank = p.pack.category == "food", "[fill in]"
    q, mrp = R.quantity(p.quantity), R.price(p.mrp)
    mrp = mrp if mrp and mrp <= 10_000_000 else None
    lines = []

    def add(key, title, text, law="fs"):
        lines.append({"key": key, "title": title, "text": text, "law": law})

    add("name", "Name of the food" if food else "Common product name", p.name.strip() or blank, "fs" if food else "lm")
    shown = blank
    if q:
        base, amount, _ = q
        step, big = (100, "m") if base == "cm" else (1000, {"g": "kg", "ml": "L"}.get(base))
        shown = f"{amount:g} units" if base == "n" else f"{amount / step:g} {big}" if amount >= step else f"{amount:g} {base}"
    add("net_quantity", "Net quantity", f"Net quantity: {shown}", "lm")
    add("mrp", "MRP", f"MRP Rs. {R.money(mrp) if mrp else '[price]'} (inclusive of all taxes)", "lm")
    each = R.unit_price(mrp, q[0], q[1]) if mrp and q else None
    if each:
        add("unit_price", "Unit sale price", f"Unit sale price: Rs. {each[0]} per {each[1]}", "lm")
    elif not (mrp and q):
        add("unit_price", "Unit sale price", "Unit sale price: Rs. [MRP divided by net quantity] per [unit]", "lm")
    if food:
        text = p.ingredients.strip()
        text = re.sub(r"^(list of )?ingredients?\s*[:\-]?\s*", "", text, flags=re.I)
        found = R.allergens_in(text)
        if p.pack.food_kind != "single":
            add("ingredients", "Ingredients, largest by weight first", f"Ingredients: {text or blank}")
        if found and p.pack.food_kind != "single":
            add("allergens", "Allergen line", f"Contains {', '.join(found)}.")
        animal = R.nonveg_in(text)
        if p.pack.food_kind not in ("water", "dairy"):
            size = R.areas(p.pack)
            need = f", at least {R.minimum(size['fs'], R.VEG_SQUARE)[0]:g} mm square" if size else ""
            add("veg_mark", "Veg or non-veg mark", (f"Brown triangle in a brown square{need} (because of {animal})" if animal else f"Green circle in a green square{need}") + ", next to the name on the front")
        if p.pack.food_kind not in ("seasoning", "water"):
            add("nutrition", "Nutrition table", nutrition_table(p, q))
        add("licence", "FSSAI licence", f"FSSAI logo, then: Lic. No. {p.licence.strip() or '[14 digits]'}")
        add("batch", "Batch number", "Batch No.: [batch code]")
        add("dates", "Dates, side by side", "Date of manufacture: [DD/MM/YY]\nUse by: [DD/MM/YY]")
    elif p.pack.category != "cosmetic":
        add("mfg_date", "Date", "Month and year of manufacture: [MM/YYYY]", "lm")
    else:
        add("veg_mark", "Colour dot", "Green dot (vegetarian origin) or red or brown dot (non-vegetarian origin), at the top of the front", "lm")
    who = "Imported by" if p.pack.imported else "Manufactured by"
    maker = p.maker.strip() or "[company name], [street and number], [city], [state] - [PIN code]"
    add("maker", "Maker or importer", maker if re.search(r"\bby\b", maker[:40], re.I) else f"{who}: {maker}", "fs" if food else "lm")
    if p.pack.imported:
        add("country", "Country of origin", f"Country of origin: {p.country.strip() or '[country]'}", "lm")
    care = p.care.strip() or "[name or office], [address with PIN code], Phone: [number], Email: [email]"
    add("care", "Consumer care", care if re.match(r"(consumer|customer)", care, re.I) else f"Consumer care: {care}", "lm")

    a = R.areas(p.pack)
    for line in lines:
        # On food packs Legal Metrology sets the letter height only for these four. Dates follow the expiry date.
        by_lm = line["law"] == "lm" and (not food or line["key"] in ("net_quantity", "mrp", "care")) or line["key"] == "dates"
        line["min_mm"] = R.minimum(a["lm"], R.LM_HEIGHTS)[0] if a and by_lm else R.minimum(a["fs"], R.FS_HEIGHTS)[0] if a else None
        if line["key"] == "veg_mark":
            line["min_mm"] = None
    # Typed but not understood: say so, or the blank on the sheet looks like the app lost it.
    unread = [{"field": field, "title": title, "message": f"We could not read “{typed.strip()}”. {how}"} for field, title, typed, got, how in (
        ("quantity", "Net quantity", p.quantity, q, "Type the amount with its unit, such as 100 g, 500 ml or 12 units."),
        ("mrp", "MRP", p.mrp, mrp, "Type the price in figures, such as 60.")) if typed.strip() and not got]
    return {"lines": lines, "warnings": unread + warnings(p, lines)}


def nutrition_table(p, q):
    n = dict(p.nutrition)
    if not n:
        return "Nutritional information per 100 g: " + ", ".join(f"{k}: [value]" for k in R.NUTRIENTS)
    n.setdefault("Energy (kcal)", round(R.energy(n)))
    unit = "ml" if q and q[0] == "ml" else "g"
    rows = [f"Nutritional information (approximate values) | Per 100 {unit} | % RDA per serving"]
    for k in R.NUTRIENTS:
        if k in n:
            share = f"{n[k] * p.serving / R.RDA[k]:.1f}%" if p.serving and k in R.RDA else "-"
            rows.append(f"{k} | {n[k]:g} | {share}")
        else:
            rows.append(f"{k} | [value] | -")
    count = f"{q[1] / p.serving:.1f}".rstrip("0").rstrip(".") if q and p.serving and q[0] in ("g", "ml") else "[number]"
    rows.append(f"Serving size: {f'{p.serving:g}' if p.serving else '[number]'} {unit} | Servings per pack: {count}")
    return "\n".join(rows)


def warnings(p, lines):
    """Run the checker on the text just written. Blanks and sizes are left out, because they are not mistakes yet.
    So is "please check", except for an address that was typed without its PIN code."""
    f = {}
    for line in lines:
        ready = "[" not in line["text"]
        for key in (["mfg_date", "expiry_date"] if line["key"] == "dates" else [line["key"]]):
            f[key] = R.Reading(value=line["text"], status="found" if ready else "unsure")
    if "veg_mark" in f:
        f["veg_mark"].value = "brown" if "Brown" in f["veg_mark"].value else "green"
    return [{"field": r["fields"][0] if r["fields"] else None, "title": r["title"], "message": r["message"], "clause": r["clause"], "url": r["url"]} for r in R.run(f, p.pack)
            if r["status"] == R.FIX or (r["status"] == R.CHECK and r["fields"] == ["maker"] and f["maker"].status == "found")]
