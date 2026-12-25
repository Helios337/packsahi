"""Label rules. Each @rule is one check and names the legal text it comes from.

A check returns (status, message) or (status, message, fix text) or
(status, message, fix text, fields to highlight).
"""
import math
import re
from calendar import monthrange
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, Field as F

OK, FIX, CHECK, LATER, NA = "ok", "fix", "check", "later", "na"

LM_URL = "https://www.khaitanco.com/sites/default/files/2026-03/Legal%20Metrology%20%28Packaged%20Commodities%29%20Rules%202011.pdf"
FS_URL = "https://www.fssai.gov.in/docs/food-law/regulations/Comp_Labelling_Display_Version_IX_04_12_2026.pdf"
LAWS = {
    "LM": ("Legal Metrology (Packaged Commodities) Rules 2011", LM_URL),
    "FS": ("FSSAI Labelling and Display Regulations 2020", FS_URL),
}

FIELDS = {
    "name": "Product name", "net_quantity": "Net quantity", "mrp": "MRP", "unit_price": "Unit sale price",
    "maker": "Maker, packer or importer", "care": "Consumer care", "mfg_date": "Manufacture or packing date",
    "expiry_date": "Expiry or use by date", "best_before": "Best before", "batch": "Batch number",
    "ingredients": "Ingredients", "allergens": "Allergen line", "nutrition": "Nutrition table",
    "licence": "FSSAI licence number", "country": "Country of origin", "claims": "Claims", "veg_mark": "Veg or non-veg mark",
}


class Reading(BaseModel):
    """One field as read from the label, or as corrected by the user."""
    value: str = F("", max_length=6000)
    status: Literal["found", "missing", "unsure"] = "unsure"
    side: int | None = None
    box: list[float] | None = None      # x0, y0, x1, y1 as fractions of the side
    height_mm: float | None = None      # letter height, or the square's side for the veg mark
    estimated: bool = False             # True for photos, where height_mm and clear are fractions of the photo's height
    clear: list[float | None] | None = None  # free space above, below, left, right of net quantity, in mm
    by_user: bool = False


class Pack(BaseModel):
    """What the user tells us about the pack."""
    category: Literal["food", "cosmetic", "electronic", "other"] = "food"
    food_kind: Literal["mixed", "single", "seasoning", "water", "dairy"] = "mixed"
    shape: Literal["box", "pouch", "round", "other"] = "pouch"
    height: float | None = F(None, gt=0, le=3000)   # mm
    width: float | None = F(None, gt=0, le=3000)    # mm, or diameter when round
    depth: float | None = F(None, ge=0, le=3000)    # mm, boxes only
    imported: bool = False
    all_sides: bool = True
    qr: bool = False                                # the pack tells buyers to scan a code for the address or other details
    later: list[Literal["batch", "dates", "mrp"]] = []
    sulphite: Literal["", "yes", "no"] = ""

    def stamped(self, key):
        group = {"batch": "batch", "mfg_date": "dates", "expiry_date": "dates", "mrp": "mrp", "unit_price": "mrp"}
        return group.get(key) in self.later


# ---------- helpers ----------

NUM = r"(\d[\d,]*(?:\.\d+)?|\.\d+)"
UNITS = {
    "kg": ("g", 1000), "kgs": ("g", 1000), "g": ("g", 1), "gm": ("g", 1), "gms": ("g", 1), "gram": ("g", 1), "grams": ("g", 1), "mg": ("g", .001),
    "ml": ("ml", 1), "l": ("ml", 1000), "ltr": ("ml", 1000), "ltrs": ("ml", 1000), "litre": ("ml", 1000), "litres": ("ml", 1000), "liter": ("ml", 1000),
    "cm": ("cm", 1), "m": ("cm", 100), "metre": ("cm", 100), "metres": ("cm", 100),
}
COUNT = ("n", "no", "nos", "u", "unit", "units", "number", "pc", "pcs", "piece", "pieces", "pair", "pairs", "set", "sets")
UNITS.update({u: ("n", 1) for u in COUNT})
UNIT = r"(" + "|".join(sorted(UNITS, key=len, reverse=True)) + r")(?![a-z])"
MONEY = r"(?:rs\.?|inr|₹)"


def number(text):
    return float(text.replace(",", ""))


def quantity(text):
    """'4 x 50 g' -> ('g', 200.0, 'g'): base unit, total in base units, unit as printed."""
    m = re.search(r"(?:(\d+)\s*[a-z ]{0,12}[x×*]\s*)?" + NUM + r"\s*" + UNIT, text, re.I)
    if not m:
        return None
    base, factor = UNITS[m[3].lower()]
    return base, number(m[2]) * factor * int(m[1] or 1), m[3]


def price(text):
    """The amount after a rupee sign, or a lone number such as '45.00' or '45/-'."""
    m = re.search(MONEY + r"[\s.:]*" + NUM, text, re.I) or re.search(r"(?<![\d.])" + NUM + r"(?=\s*(?:/-|\(|incl|$))", text, re.I)
    return number(m[1]) if m else None


def money(value):
    return str(Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def unit_price(mrp, base, amount):
    """Rule 6(11): (price, unit), or None when the unit price equals the MRP."""
    small, big, step = {"g": ("g", "kg", 1000), "ml": ("ml", "litre", 1000), "cm": ("cm", "metre", 100), "n": ("unit", "unit", 1)}[base]
    if amount == step or amount <= 0:
        return None
    exact = Decimal(str(mrp)) / Decimal(str(amount))
    return (money(exact * step), big) if amount > step else (money(exact), small)


# Upper limit of the panel area in sq cm, minimum height in mm
LM_HEIGHTS = [(50, 1.0), (100, 1.5), (500, 2.5), (2500, 4.0), (math.inf, 6.0)]
FS_HEIGHTS = [(200, 1.0), (500, 2.0), (2500, 3.0), (math.inf, 6.0)]
VEG_SQUARE = [(100, 6.0), (500, 8.0), (2500, 12.0), (math.inf, 16.0)]


def areas(pack):
    """Panel area under each law, and total surface, in sq cm. The two laws differ on purpose."""
    if not pack.height or not pack.width:
        return None
    h, w, d = pack.height / 10, pack.width / 10, (pack.depth or 0) / 10
    if pack.shape == "round":
        around = math.pi * w * h
        return {"lm": .4 * around, "fs": .4 * around, "surface": around + math.pi * w * w / 2}
    if pack.shape == "box":
        return {"lm": h * w, "fs": .4 * h * max(w, d), "surface": 2 * (h * w + h * d + w * d)}
    surface = 2 * h * w
    if pack.shape == "pouch":
        return {"lm": h * w, "fs": .2 * surface, "surface": surface}
    return {"lm": .4 * surface, "fs": .2 * surface, "surface": surface}


def minimum(area, table):
    """Minimum height for an area. Within 5% of a limit the stricter band applies, and the note says so."""
    for i, (limit, mm) in enumerate(table):
        if area <= limit:
            if area > .95 * limit:
                return table[i + 1][1], f" Your pack is close to the {limit} sq cm limit, so we used the stricter size."
            return mm, ""


def blank(key, value):
    """A heading such as "MFD:" or "MRP Rs." with no real value next to it."""
    if key == "batch":
        return re.fullmatch(r"(?:batch|lot|code|number|no|b|\W)*(?:see\b.*)?", value, re.I | re.S)
    if key in ("mfg_date", "expiry_date"):
        return not any(printed_dates(value))
    return key == "mrp" and not price(value) or key == "unit_price" and not re.search(r"\d", value)


# What a value must have to be more than its heading, for details whose own rule names the fault once the reading is sure
MORE = {"licence": r"\d", "net_quantity": r"\d", "care": r"\d|@"}


def absent(f, pack, key, what, fix):
    """The shared answer when a field was not cleanly found. None means it was found."""
    x = f[key]
    found = x.status == "found" and x.value.strip()
    if found and not blank(key, x.value):
        return None
    if pack.stamped(key):
        return LATER, f"{what}: you said this is stamped at packing. Leave a clear, unprinted space for it.", fix
    if found:
        return CHECK, f"We see the heading for {what[0].lower() + what[1:]}, but no real value next to it.", fix
    if x.status == "missing":
        if x.by_user or pack.all_sides:
            return FIX, f"{what} is missing from the label.", fix
        return CHECK, f"{what} is not on the sides you uploaded. Add the other sides, or check it yourself.", fix
    if x.value.strip() and (blank(key, x.value) or key in MORE and not re.search(MORE[key], x.value)):
        return CHECK, f"We see the heading for “{FIELDS[key]}”, but could not read what comes after it.", fix
    if x.value.strip():
        return CHECK, f"We are not sure we read “{FIELDS[key]}” correctly. Is this what the label says?", fix
    return CHECK, f"We could not find “{FIELDS[key]}”. Is it on the label?", fix


# "INS 211" or "E211", but not the amount in "Vitamin E 400 mg"
INS = r"\b(?:ins[\s-]*|(?<!vitamin )e[\s-]?(?=\d{3,4}[a-z]?\b(?!\s*(?:m?c?g|iu|kcal)\b)))"
NONVEG = (r"\beggs?\b(?![- ]?free)|\b(egg (?:powder|white|yolk)|albumen|chicken|mutton|lamb|beef|pork|bacon|ham|meat|lard|tallow|gelatine?|fish|"
          r"anchov\w+|tuna|salmon|sardines?|prawns?|shrimps?|crab|lobster|squid|shellfish|clams?|mussels?|oysters?(?! mushrooms?)|duck|keema|animal (?:fat|rennet)|collagen|bone (?:broth|meal|extract)|cochineal|carmine|isinglass)\b|" + INS + r"(?:120|441)\b")
# Phrases that contain an allergen or animal word but are not one, or are exempt as refined oils and wheat syrups (5(14)).
NOT_ALLERGEN = (r"\bcoconut milk|\brice milk|(?<=almond )milk|(?<=cashew )milk|(?<=soy )milk|(?<=soya )milk|(?<=oat )milk|(?:cocoa|shea|kokum|mango) butter|"
                r"(?<=peanut )butter|(?<=cashew )butter|(?<=almond )butter|(?<=nut )butter|(?:vanaspati|vegetable) ghee|"
                r"cream of tartar|coconut cream|non[- ]dairy creamer|(?:soya?\s?beans?|soya?|groundnut|peanut|almond|walnut|fish) oil|\boils?\s*[(\[{][^)\]}]*[)\]}]|"
                r"(?:wheat|barley)[- ]based (?:glucose|maltodextrin|dextrose)\w*|(?:wheat|barley) glucose syrup|"
                r"(?:ragi|jowar|bajra|rice|besan|makki|corn|singhara|kuttu|gram) (?:atta|suji|sooji|rava)|idli rava|egg[- ]free|milk thistle")
ALLERGENS = {
    "Wheat": r"\b(wheat|maida|suji|sooji|rava|semolina|atta|dalia|refined flour|durum|bread ?crumbs?)\b",
    "Barley": r"\b(barley|malt|malted)\b", "Rye": r"\brye\b", "Oats": r"\b(oats?|oatmeal)\b", "Spelt": r"\bspelt\b",
    "Crustacean": r"\b(prawns?|shrimps?|crab|lobster|krill|crustaceans?)\b",
    "Milk": r"\b(milk|ghee|butter(?! beans?)|buttermilk|curd|dahi|paneer|chh?ena|malai|khoya|khoa|mawa|cheese|whey|casein\w*|cream|lactose|yogh?urt)\b",
    "Egg": r"\b(eggs?|albumen)\b", "Fish": r"\b(fish|anchov\w+|tuna|salmon|sardines?)\b",
    "Nut": r"\b(peanuts?|groundnuts?|almonds?|badam|cashews?|cashewnuts?|kaju|walnuts?|akhrot|pistachios?|pista|hazelnuts?|pecans?|macadamia|moong ?(?:ph|f)ali|(?:tree|mixed|brazil) ?nuts?)\b",
    "Soy": r"\b(soy|soya|soyabeans?|soybeans?|tofu)\b",
}
DECLARED = {**{k: ALLERGENS[k] for k in ("Rye", "Spelt")}, "Wheat": r"\bwheat\b", "Barley": r"\bbarley\b", "Oats": r"\boats?\b", "Crustacean": r"\bcrustaceans?\b",
            "Milk": r"\bmilk\b", "Egg": r"\beggs?\b", "Fish": r"\bfish\b", "Nut": r"\b(tree)?nuts?\b", "Soy": r"\bsoya?(beans?)?\b"}


# "Artificial flavouring substances (chocolate milk)" names a taste, not an ingredient, unless it says "contains".
FLAVOUR = r"\b(?:flavou?r\w*|artificial|nature[- ]identical)[^,;()\[\]]{0,30}[(\[](?![^)\]]*contain)[^)\]]*[)\]]"


def ingredient_text(f):
    # Cut at an allergen statement, but not inside an ingredient such as "Seasoning (contains milk solids)".
    text = re.split(r"\bmay contain|\ballergen|(?:\n|\.\s*)\s*contains?\b(?!\s*(?:permitted|added|one or more|natural|artificial|colou?r|flavou?r))",
                    f["ingredients"].value, flags=re.I)[0]
    return re.sub(r"\s+", " ", text)


def allergens_in(text):
    """{'Milk': 'ghee', ...}: the declared name the law asks for, and the word that triggered it."""
    text = re.sub(NOT_ALLERGEN + "|" + FLAVOUR, " ", text, flags=re.I)
    return {name: m[0].lower() for name, pattern in ALLERGENS.items() if (m := re.search(pattern, text, re.I))}


def nonveg_in(text):
    text = re.sub(r"\bfish oil", "fish", text, flags=re.I)      # exempt from the allergen line, but not from the brown mark
    m = re.search(NONVEG, re.sub(NOT_ALLERGEN + r"|\b(?:veg|vegan|vegetable|vegetarian|plant[- ]based|mock) (?:chicken|mutton|meat|ham|fish|gelatine?)", " ", text, flags=re.I), re.I)
    return m[0].lower() if m else None


NUTRIENTS = {
    "Energy (kcal)": r"energy|calorific value|calories", "Protein (g)": r"protein", "Carbohydrate (g)": r"carbohydrates?|carbs",
    "Total sugars (g)": r"(?<!added )sugars?", "Added sugars (g)": r"added sugars?",
    "Total fat (g)": r"(?<!saturated )(?<!sat )(?<!trans )\bfat\b", "Saturated fat (g)": r"(?<![a-z])(?<!un )sat(?:urated)?\.? fat(?:ty acids?)?",
    "Trans fat (g)": r"trans[ -]?fat(?:ty acids?)?", "Cholesterol (mg)": r"cholesterol", "Sodium (mg)": r"sodium",
}
RDA = {"Energy (kcal)": 2000, "Total fat (g)": 67, "Saturated fat (g)": 22, "Trans fat (g)": 2, "Added sugars (g)": 50, "Sodium (mg)": 2000}


def nutrients(text):
    """First number printed after each nutrient name, taken as the per 100 g column."""
    text = re.sub(r"\s+", " ", text)
    found = {}
    for name, pattern in NUTRIENTS.items():
        if m := re.search(r"(?:" + pattern + r")[^\d]{0,30}?" + NUM, text, re.I):
            found[name] = number(m[1])
    return found


def energy(n):
    return 4 * n.get("Carbohydrate (g)", 0) + 4 * n.get("Protein (g)", 0) + 9 * n.get("Total fat (g)", 0)


PIN = r"(?<!\d)[1-9]\d{2}\s?\d{3}(?!\d)"
EMAIL = r"[\w.+-]+@[\w-]+\.[\w.-]+"
# mobile, toll-free, or landline with its area code. Labels group the digits in many ways.
PHONE = r"(?<!\d)(?:(?:\+?91[\s-]?)?[6-9](?:[\s-]?\d){9}|1[89]00(?:[\s-]?\d){6,9}|\(?(?:\+91[\s-]?|0)\d{2,4}\)?[\s-]?\d(?:[\s-]?\d){5,7})(?!\d)"
SOURCED_BY = r"\b(?:manufactured|mfg|mfd|marketed|mkt|mktd|packed|pkd)\b[^\n]{0,30}?\bby\b"
FOOD_LAW = "Food follows the FSSAI rule for this instead."
NOT_FOOD = "This is a food rule."

RULES = []


def rule(id, title, law, clause, weight, hi):
    """weight orders 'Fix first': 1 = safety or traceability, 2 = price, quantity or identity, 3 = size and layout."""
    def add(fn):
        RULES.append({"id": id, "title": title, "law": law, "clause": clause, "weight": weight, "hi": hi, "fn": fn})
        return fn
    return add


# ---------- all products: Legal Metrology ----------

@rule("lm-name", "Common product name", "LM", "Rule 6(1)(b)", 2, "पैक पर उत्पाद का सामान्य नाम लिखा होना चाहिए।")
def product_name(f, p):
    if p.category == "food":
        return NA, FOOD_LAW
    if f["name"].status != "found" and p.category == "electronic" and p.qr:
        return OK, "Electronics may give the product name through the QR code."
    return absent(f, p, "name", "The common product name", "[common name, for example: Stainless steel bottle]") or (OK, f"Found “{f['name'].value}”.")


@rule("lm-maker", "Maker, packer or importer", "LM", "Rules 6(1)(a) and 10", 2, "निर्माता, पैकर या आयातक का नाम और पूरा पता होना चाहिए।")
def maker(f, p):
    if p.category == "food":
        return NA, FOOD_LAW
    who = "Imported by" if p.imported else "Manufactured by"
    fix = f"{who}: [company name], [street and number], [city], [state] - [PIN code]"
    if gap := absent(f, p, "maker", "The maker's name and address", fix):
        return gap
    text = f["maker"].value
    if p.imported and not re.search(r"import", text, re.I):
        return FIX, "Imported packs must name the importer and give the importer's address.", fix
    if not re.search(PIN, text):
        if p.category == "electronic" and p.qr:
            return OK, "Name found. Electronics may give the address through the QR code."
        return CHECK, "We see no PIN code. The rule asks for a complete address, including the PIN code.", fix
    return OK, "Name and address with PIN code found."


@rule("lm-origin", "Country of origin", "LM", "Rule 6(1)(aa)", 2, "आयातित उत्पाद पर मूल देश का नाम होना चाहिए।")
def origin(f, p):
    if not p.imported:
        return NA, "Only imported products need this."
    return absent(f, p, "country", "The country of origin", "Country of origin: [country]") or (OK, f"Found “{f['country'].value}”.")


@rule("lm-quantity", "Net quantity and unit", "LM", "Rules 6(1)(c), 12 and 13", 2, "शुद्ध मात्रा सही मानक इकाई (g, kg, ml, L या संख्या) में होनी चाहिए।")
def net_quantity(f, p):
    if gap := absent(f, p, "net_quantity", "The net quantity", "Net quantity: [number] g"):
        return gap
    text = f["net_quantity"].value
    q = quantity(text)
    if not q:
        return CHECK, "We could not read a number and unit in the net quantity.", "Net quantity: [number] g"
    base, amount, printed = q
    big = {"g": "kg", "ml": "L", "cm": "m"}.get(base)
    step = 100 if base == "cm" else 1000
    right = f"{amount:g} {base}" if base != "n" else f"{amount:g} units"
    if big and amount >= step:
        right = f"{amount / step:g} {big}"
    fix = f"Net quantity: {right}"
    if m := re.search(r"\b(?:approx\w*|about|average|minimum|not less than|up to)\b|±|\+/-", text, re.I):
        return FIX, f"Remove “{m[0]}”. The quantity must not use words that make it vague or exaggerated.", fix
    if re.search(r"when packed", text, re.I):
        return CHECK, "“When packed” is only allowed for some goods that lose weight after packing, such as soap. Check that yours is one of them.", fix
    unit = printed.lower()
    if big and ((amount < step and unit in ("kg", "kgs", "l", "ltr", "litre", "m")) or (amount > step and UNITS[unit][1] == 1 and "x" not in text.lower())):
        return FIX, f"Under 1 {big} use {base}. From 1 {big} upward use {big}.", fix
    if unit in ("gm", "gms", "kgs", "ltr", "ltrs"):
        return CHECK, f"“{printed}” is not the standard unit symbol. Use g, kg, ml or L.", fix
    return OK, f"Found “{text.strip()}”."


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def printed_dates(text):
    """(the real dates as (year, month, day), the first date that cannot exist). The day is 0 when only a month is printed."""
    text = re.sub(r"\b(20\d\d)[-/.](\d\d)[-/.](\d\d)\b", r"\3/\2/\1", text)
    real, wrong = [], None
    for m in re.finditer(r"(?<!\d)(?:(\d{1,2})\s*[-/.]?\s*)?(?<![a-z])(" + "|".join(MONTHS) + r")[a-z]*[-/.,'\s]*(20\d\d|\d\d)(?!\d)|(?<![\d/.-])(?:(\d{1,2})\s?[-/.]\s?)?(\d{1,2})\s?[-/.]\s?(20\d\d|\d\d)(?![\d/])", text, re.I):
        day, month = int(m[1] or m[4] or 0), MONTHS.index(m[2].lower()) + 1 if m[2] else int(m[5])
        year = int(m[3] or m[6]) % 100 + 2000
        if 1 <= month <= 12 and day <= monthrange(year, month)[1]:
            real.append((year, month, day))
        else:
            wrong = wrong or m[0].strip()
    return real, wrong


def bad_date(value):
    """What to say when the only date printed cannot exist, or None."""
    real, wrong = printed_dates(value)
    return (FIX, f"“{wrong}” is not a real date. Write the day first, then the month and the year.") if wrong and not real else None


@rule("lm-date", "Month and year of manufacture", "LM", "Rule 6(1)(d)", 2, "निर्माण का महीना और वर्ष लिखा होना चाहिए।")
def made_on(f, p):
    if p.category == "food":
        return NA, FOOD_LAW
    if p.category == "cosmetic":
        return NA, "Cosmetics follow the Drugs and Cosmetics Rules for dates, which this app does not cover."
    return absent(f, p, "mfg_date", "The month and year of manufacture", "Month and year of manufacture: [MM/YYYY]") or bad_date(f["mfg_date"].value) or (OK, f"Found “{f['mfg_date'].value}”.")


@rule("lm-mrp", "MRP, inclusive of all taxes", "LM", "Rule 6(1)(e)", 2, "एमआरपी रुपये में और “सभी करों सहित” लिखी होनी चाहिए।")
def mrp(f, p):
    x = f["mrp"]
    amount = price(x.value) if x.status == "found" else None
    fix = f"MRP Rs. {money(amount) if amount else '[price]'} (inclusive of all taxes)"
    if gap := absent(f, p, "mrp", "The MRP", fix):
        return gap
    if re.search(r"\b(offer|discount|deal|now only|special price)\b", x.value, re.I) or not re.search(r"m\.?\s?r\.?\s?p|max\w*\.? retail", x.value, re.I):
        return CHECK, "This may be an offer price and not the MRP. The words “MRP” or “maximum retail price” must sit next to it.", fix
    if not re.search(r"incl[a-z.]*\s*(?:of\s*)?all\s*tax", x.value, re.I):
        return FIX, "The MRP must say it includes all taxes.", fix
    return OK, f"Found Rs. {money(amount)}, inclusive of all taxes."


@rule("lm-unit-price", "Unit sale price", "LM", "Rule 6(11)", 2, "प्रति ग्राम, किलो, मिली या लीटर की इकाई कीमत सही होनी चाहिए।")
def unit_sale_price(f, p):
    amount, q = price(f["mrp"].value), quantity(f["net_quantity"].value)
    known = amount and q and f["mrp"].status == f["net_quantity"].status == "found"
    want = unit_price(amount, q[0], q[1]) if known else None
    if known and want is None:
        return NA, "Not needed, because the unit price is the same as the MRP."
    fix = f"Unit sale price: Rs. {want[0]} per {want[1]}" if want else "Unit sale price: Rs. [MRP divided by net quantity] per g"
    if gap := absent(f, p, "unit_price", "The unit sale price", fix):
        return gap
    if not known:
        return CHECK, "We need a clear MRP and net quantity to work this out. Confirm those first.", fix
    text = f["unit_price"].value
    m = re.search(NUM + r"\s*(?:/-)?\s*(?:/|per)\s*(\d+\s*)?" + UNIT, text, re.I)
    if not m:
        return CHECK, "We could not read the unit price as an amount per unit.", fix
    base, factor = UNITS[m[3].lower()]
    want_base, want_factor = UNITS[want[1]]
    sum_ = f"Rs. {money(amount)} for {q[1]:g} {'units' if q[0] == 'n' else q[0]} is Rs. {want[0]} per {want[1]}"
    if base != want_base or factor != want_factor or (m[2] and int(m[2]) != 1):
        return FIX, f"Give the price per {want[1]} for this pack size. {sum_}.", fix
    if abs(number(m[1]) - float(want[0])) > .0051:
        return FIX, f"The unit price is wrong. {sum_}, but the label says {m[1]}.", fix
    return OK, f"Correct: {sum_}."


@rule("lm-care", "Consumer care contact", "LM", "Rule 6(2)", 2, "शिकायत के लिए नाम, पता, फोन और ईमेल होना चाहिए।")
def care(f, p):
    fix = "Consumer care: [name or office], [address with PIN code], Phone: [number], Email: [email]"
    if gap := absent(f, p, "care", "The consumer care contact", fix):
        return gap
    text = f["care"].value
    lacking = [n for n, pattern in (("phone number", PHONE), ("email address", EMAIL)) if not re.search(pattern, text)]
    if lacking:
        return FIX, f"Consumer care has no {' or '.join(lacking)}.", fix
    if not re.search(PIN + r"|address|above|same as", text, re.I) and not (p.category == "electronic" and p.qr):
        return CHECK, "Phone and email found, but no address. Add one, or point to the address already on the label.", fix
    return OK, "Address, phone and email found."


def heights(f, area, table, keys):
    """Shared letter height check for both laws."""
    if area is None:
        return CHECK, "Enter the pack height and width so we can work out the minimum letter size."
    need, note = minimum(area, table)
    sized = {k: f[k] for k in keys if f[k].status != "missing" and f[k].height_mm}
    if not sized:
        return CHECK, f"Letters must be at least {need:g} mm tall. We could not measure them on this file, so print it at full size and measure them.{note}"
    photo = any(x.estimated for x in sized.values())
    blind = [k for k in keys if f[k].status != "missing" and k not in sized]
    unmeasured = f" Not measured: {', '.join(FIELDS[k] for k in blind)}." if blind else ""
    # A pack rarely fills the photo, so photo sizes read low. They can pass a check but never prove a fault.
    low = {k: x for k, x in sized.items() if x.height_mm < need * (1 if x.estimated else .95)}
    listed = ", ".join(f"{FIELDS[k]} {x.height_mm:.1f} mm" for k, x in low.items())
    if not low:
        close = [k for k, x in sized.items() if x.height_mm < need]
        if close:
            return CHECK, f"Letters are very close to the {need:g} mm minimum. Ask your designer to confirm.{note}", None, close
        if any(f[k].value and not f[k].by_user for k in blind):
            return CHECK, f"What we measured is at least {need:g} mm tall.{unmeasured} Check those yourself.{note}", None, blind
        return OK, f"Measured capitals and numbers are at least {need:g} mm tall.{unmeasured}{note}", None, list(sized)
    fix = f"Set capitals and numbers to at least {need:g} mm tall for: {', '.join(FIELDS[k] for k in low)}"
    if photo:
        return CHECK, f"These look small in the photo, which is only an estimate: {listed}. The minimum is {need:g} mm.{note}", fix, list(low)
    return FIX, f"Too small: {listed}. The minimum is {need:g} mm for this pack.{note}", fix, list(low)


@rule("lm-height", "Letter height: quantity, MRP, expiry, care", "LM", "Rule 7, Table I", 3, "मात्रा, एमआरपी, एक्सपायरी और ग्राहक सेवा के अक्षर तय न्यूनतम ऊँचाई के होने चाहिए।")
def lm_height(f, p):
    a = areas(p)
    keys = ["net_quantity", "mrp", "expiry_date", "care"]
    if p.category != "food":
        keys += ["name", "maker", "mfg_date", "unit_price", "country"]
    return heights(f, a and a["lm"], LM_HEIGHTS, [k for k in keys if not p.stamped(k)])


@rule("lm-space", "Clear space around net quantity", "LM", "Rule 8(1)", 3, "शुद्ध मात्रा के चारों ओर तय खाली जगह होनी चाहिए।")
def clear_space(f, p):
    x = f["net_quantity"]
    if x.status == "missing" or not x.clear or not x.height_mm:
        return CHECK, "Leave space equal to the number's height above and below the net quantity, and twice that on each side. We could not measure it here."
    h = x.height_mm
    tight = [f"{name} {gap:.1f} mm, needs {h * k:.1f} mm" for name, gap, k in zip(("above", "below", "left", "right"), x.clear, (1, 1, 2, 2)) if gap is not None and gap < .9 * h * k]
    if not tight:
        return OK, "Enough clear space around the net quantity.", None, ["net_quantity"]
    return (CHECK if x.estimated else FIX), f"Other print is too close to the net quantity: {'; '.join(tight)}.", \
        f"Keep {h:.1f} mm clear above and below the net quantity, and {2 * h:.1f} mm on the left and right", ["net_quantity"]


# ---------- food: FSSAI ----------

def small(p):
    a = areas(p)
    return bool(a and a["surface"] <= 100)


SMALL = "Packs with a total surface up to 100 sq cm are exempt (Regulation 8(1)). Print it on the outer multi-unit pack."


@rule("fs-name", "Name of the food on the front", "FS", "Regulation 5(1)", 2, "खाद्य पदार्थ का सही नाम पैक के सामने होना चाहिए।")
def food_name(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if gap := absent(f, p, "name", "The name of the food", "[name that says what the food is, for example: Masala peanut snack]"):
        return gap
    if f["name"].side:
        return CHECK, "We found the name, but not on the first side you uploaded. It must be on the front of the pack."
    return OK, f"Found “{f['name'].value}”. Make sure it says what the food is, not only the brand."


@rule("fs-ingredients", "Ingredient list", "FS", "Regulation 5(2)", 1, "सामग्री की सूची वजन के घटते क्रम में होनी चाहिए।")
def ingredients(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if p.food_kind == "single":
        return NA, "Single-ingredient foods do not need an ingredient list."
    if small(p):
        return NA, SMALL
    fix = "Ingredients: [every ingredient, largest by weight first]"
    if gap := absent(f, p, "ingredients", "The ingredient list", fix):
        return gap
    text = f["ingredients"].value
    if not re.search(r"\bingredients?\b", text, re.I) and not f["ingredients"].by_user:
        return CHECK, "The list needs a heading such as “Ingredients”.", fix
    if m := re.search(r"\b(?:edible |refined )*vegetable oils?\b(?!\*?\s*[(\[{:-])", text, re.I):
        note = re.search(r"type of (?:edible )?(?:vegetable )?oil|denotes|\b(?:palm\w*|sunflower|rice ?bran|cotton ?seed|groundnut|soya\w*|mustard|sesame|corn) oil", text, re.I)
        return CHECK if note else FIX, f"“{m[0]}” is not specific enough. Name the oil{' here, or make sure your note on the pack names it' if note else ''}.", "[name of the oil, for example: Palmolein oil or Groundnut oil]"
    return OK, "Ingredient list found. Only you can confirm that it is complete and in the right order."


SERVING = {"serving size": r"serv\w*\s*size|per serv\w*[^%]{0,12}\d", "servings per pack": r"serv\w*\s*per\s*(?:pack|container|bottle)|(?:no\.?|number) of serv|serves\s*:?\s*\d"}


@rule("fs-nutrition", "Nutrition table", "FS", "Regulation 5(3)", 2, "पोषण तालिका में सभी ज़रूरी पोषक तत्व, सर्विंग और %RDA होने चाहिए।")
def nutrition(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if p.food_kind in ("seasoning", "water"):
        return NA, "This kind of food is exempt from the nutrition table, unless you make a nutrition or health claim."
    if small(p):
        return NA, SMALL
    fix = "Nutritional information per 100 g: Energy (kcal), Protein (g), Carbohydrate (g), Total sugars (g), Added sugars (g), Total fat (g), Saturated fat (g), Trans fat (g), Sodium (mg)"
    if p.food_kind == "single" and f["nutrition"].status != "found":
        return CHECK, "Single-ingredient foods are exempt only if they are unprocessed. If yours is processed, add the table.", fix
    if gap := absent(f, p, "nutrition", "The nutrition table", fix):
        return gap
    text = f["nutrition"].value
    n = nutrients(text)
    need = [k for k in NUTRIENTS if k != "Cholesterol (mg)"]
    fat = n.get("Total fat (g)")
    if fat is not None and fat <= .5:
        need = [k for k in need if k not in ("Saturated fat (g)", "Trans fat (g)")]
    elif allergens_in(ingredient_text(f)).keys() & {"Milk", "Egg", "Fish"} or nonveg_in(ingredient_text(f)):
        need.append("Cholesterol (mg)")
    lacking = [k for k in need if k not in n]
    if lacking:
        return FIX, f"The table does not show: {', '.join(lacking)}.", "\n".join(f"{k}: [value]" for k in lacking)
    more = [label for label, pattern in (
        ("values per 100 g or 100 ml", r"100\s*(?:g|ml)|per pack"), ("% RDA per serving", r"rda|recommended dietary"), *SERVING.items()) if not re.search(pattern, text, re.I)]
    if more:
        return FIX, f"The table does not show: {', '.join(more)}.", "Serving size: [number] g | Servings per pack: [number] | % RDA per serving"
    stated, worked = n["Energy (kcal)"], energy(n)
    if worked and abs(stated - worked) > .1 * worked:   # 221 of 226 real Indian packs fall within 10%
        return CHECK, f"Energy says {stated:g} kcal, but the protein, carbohydrate and fat add up to about {worked:.0f} kcal. The rules do not say how close they must be, so check with your lab."
    return OK, "All the required nutrients, serving details and %RDA are there."


@rule("fs-veg", "Veg or non-veg mark", "FS", "Regulation 5(4)", 1, "शाकाहारी (हरा गोला) या मांसाहारी (भूरा त्रिकोण) निशान सही और सही आकार का होना चाहिए।")
def veg_mark(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if p.food_kind in ("water", "dairy"):
        return NA, "Water, carbonated water, liquid milk, milk powder and honey do not need this mark."
    x, animal = f["veg_mark"], nonveg_in(ingredient_text(f))
    a = areas(p)
    need, note = minimum(a["fs"], VEG_SQUARE) if a else (None, "")
    size = f", at least {need:g} mm square" if need else ""
    fix = f"{'Brown triangle in a brown square' if animal else 'Green circle in a green square'}{size}, next to the product name on the front"
    if animal and x.value == "green":
        if x.status == "found":
            return FIX, f"The mark is green, but the ingredients list {animal}. This food needs the brown non-veg mark.", fix, ["veg_mark", "ingredients"]
        return CHECK, f"The mark looks green, but the ingredients list {animal}, which needs the brown non-veg mark. Is the “{FIELDS['veg_mark']}” really green?", fix, ["veg_mark", "ingredients"]
    if gap := absent(f, p, "veg_mark", "The veg or non-veg mark", fix):
        return gap
    if f["ingredients"].status != "found" and p.food_kind != "single":
        return CHECK, "We found the mark, but need a clear ingredient list to confirm it is the right one."
    if x.value == "brown" and not animal:
        return CHECK, "The mark is brown, but we see no animal ingredient. Check which one is right."
    if x.height_mm and need and x.height_mm < need * .95:
        return (CHECK if x.estimated else FIX), f"The mark is {x.height_mm:.1f} mm wide. This pack needs at least {need:g} mm.{note}", fix
    if not x.height_mm or not need:
        return CHECK, f"The {x.value} mark matches the ingredients, but we could not check its size{size and ' (needs' + size[1:] + ')'}."
    if x.estimated:
        return OK, f"The {x.value} mark matches the ingredients. Its size is estimated from the photo.{note}"
    return OK, f"The {x.value} mark matches the ingredients and is {x.height_mm:.1f} mm wide.{note}"


# The space between two words is optional, because photo reading often drops it.
CLASSES = (r"(?:acidity ?regulators?|acidulants?|anti[- ]?oxidants?|colou?rs?|emulsifiers?|emulsifying ?salts?|flavou?r ?enhancers?|humectants?|preservatives?|sequest[er]+ants?|"
           r"stabili[sz]ers?|sweeteners?|thickeners?|dough conditioners?|(?:flour )?improvers?|propellants?|carriers?|"
           r"(?:anti[- ]?caking|anti[- ]?foaming|bulking|carbonating|emulsifying|firming|flour treatment|foaming|gelling|glazing|leavening|raising|stabili[sz]ing|thickening) ?agents?)")


def has_class(text, at):
    """(has a class, has a name). Looks in the additive's own item, before its bracket, and in the item just before."""
    starts, before, opener = [0], [""], [""]
    for i, c in enumerate(text[:at]):
        if c in "([{":
            opener.append(text[starts[-1]:i])
            starts.append(i + 1)
            before.append("")
        elif c in ")]}" and len(starts) > 1:
            starts.pop(), before.pop(), opener.pop()
        elif c in ",;":
            before[-1] = text[starts[-1]:i]
            starts[-1] = i + 1
    # "Emulsifiers INS 322, INS 471" carries the class over, "Emulsifier (INS 322), INS 202" does not
    carried = before[-1] if not re.search(r"[(\[{]", before[-1]) and re.search(r"\d{3}", before[-1]) else ""
    return any(re.search(CLASSES, part, re.I) for part in (text[starts[-1]:at], opener[-1], carried)), bool(re.search(r"[a-z]{4}", text[starts[-1]:at] + opener[-1], re.I))


@rule("fs-additives", "How additives are named", "FS", "Regulation 5(5)", 1, "हर एडिटिव का वर्ग और नाम या INS नंबर लिखा होना चाहिए।")
def additives(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if small(p):
        return NA, SMALL
    if f["ingredients"].status != "found":
        return (NA, "Single-ingredient food.") if p.food_kind == "single" else (CHECK, "We need a clear ingredient list to check additives.")
    text = ingredient_text(f)
    # Only when the class opens its item, so "caramel colour" and "TBHQ (E319): Antioxidant" pass.
    if m := re.search(r"(?:^|[,;(\[{.])\s*(?:(?:permitted|natural|synthetic|artificial|added)\s+)*(" + CLASSES + r")(?=\s*(?:[,.;)\]]|$))", text, re.I):
        return FIX, f"“{m[1]}” is given without saying which additive it is.", f"{m[1].capitalize()} (INS [number])", ["ingredients"]
    for m in re.finditer(INS + r"\d{3,4}", text, re.I):
        classed, named = has_class(text, m.start())
        if not classed:     # "INS 202" alone is a clear fault. "Paprika extract (INS 160c)" is common and only lacks the class.
            return CHECK if named else FIX, f"“{m[0]}” needs its class name before it. That is the word for what it does, such as Preservative or Colour.", f"[what it does, for example: Preservative] ({m[0]})", ["ingredients"]
    if not re.search(CLASSES, text, re.I):
        return NA, "No additives seen in the ingredient list."
    return OK, "Each additive we saw says what it does and has a name or INS number.", None, ["ingredients"]


@rule("fs-maker", "Manufactured by or Marketed by", "FS", "Regulation 5(6)", 2, "“Manufactured by” या “Marketed by” के साथ ब्रांड मालिक का पूरा पता होना चाहिए।")
def food_maker(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    fix = "Manufactured by: [company name], [street and number], [city], [state] - [PIN code]"
    if gap := absent(f, p, "maker", "The brand owner's name and address", fix):
        return gap
    text = f["maker"].value
    if p.imported and not re.search(r"import", text, re.I) and not small(p):
        return FIX, "Imported food must also carry the importer's name and address.", "Imported by: [company name], [full address in India with PIN code]"
    if not re.search(SOURCED_BY, text, re.I):
        return FIX, "Put “Manufactured by”, “Marketed by” or “Packed & Marketed by” before the name and address.", fix
    if not re.search(PIN, text):
        if p.qr:
            return OK, "Name found. The brand owner's address may be given through a barcode or QR code (Regulation 8(5))."
        return CHECK, "We see no PIN code, so the address may be incomplete.", fix
    return OK, "Name and complete address found."


@rule("fs-licence", "FSSAI licence number", "FS", "Regulation 5(7)", 1, "14 अंकों का FSSAI लाइसेंस नंबर और लोगो होना चाहिए।")
def licence(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if small(p):
        return NA, SMALL
    fix = "FSSAI logo, then: Lic. No. [14 digits]"
    if gap := absent(f, p, "licence", "The FSSAI licence number", fix):
        return gap
    runs = [re.sub(r"\D", "", m) for m in re.findall(r"\d[\d ]{6,}\d", f["licence"].value)]
    if any(len(r) == 14 and r[0] not in "12" for r in runs):
        return CHECK, "FSSAI numbers start with 1 for a licence or 2 for a registration. Compare this one with your certificate.", fix
    if any(len(r) == 14 for r in runs) and (odd := [r for r in runs if len(r) in (12, 13, 15, 16)]):
        return CHECK, f"One number has 14 digits, but {odd[0]} has {len(odd[0])}. Check it if it is also an FSSAI number.", fix
    if any(len(r) == 14 for r in runs):
        return OK, "14-digit number found. We do not check the logo, so make sure it sits with the number."
    return FIX, f"The licence number must have 14 digits. We read {max(map(len, runs), default=len(re.sub(r'\D', '', f['licence'].value)))}.", fix


@rule("fs-batch", "Batch number", "FS", "Regulation 5(9)", 1, "बैच, कोड या लॉट नंबर होना चाहिए।")
def batch(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if small(p):
        return NA, SMALL
    return absent(f, p, "batch", "The batch number", "Batch No.: [batch code]") or (OK, f"Found “{f['batch'].value}”.")


@rule("fs-dates", "Manufacture date and expiry date", "FS", "Regulation 5(10)", 1, "निर्माण या पैकिंग की तारीख और “Expiry” या “Use by” तारीख दोनों होनी चाहिए।")
def dates(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    a = areas(p)
    if a and a["surface"] < 30:
        return NA, "Packs under 30 sq cm may carry the dates on the outer multi-unit pack (Regulation 8(1A))."
    fix = "Date of manufacture: [DD/MM/YY]\nUse by: [DD/MM/YY]"
    exp = absent(f, p, "expiry_date", "The expiry or use by date", fix)
    if exp and exp[0] == FIX and f["best_before"].status == "found":
        return FIX, "“Best before” is only an extra. The label must also give an “Expiry” or “Use by” date.", fix, ["best_before"]
    made = absent(f, p, "mfg_date", "The manufacture or packing date", fix)
    if exp and exp[0] == FIX:
        return FIX, exp[1] + (" So is the manufacture or packing date." if made and made[0] == FIX else ""), fix
    if made and made[0] == FIX:
        return FIX, made[1] + " Only foods that last 7 days or less can leave it out.", fix
    if exp or made:
        return (exp or made)[:2] + (fix,)
    both = ["mfg_date", "expiry_date"]
    if gap := bad_date(f["mfg_date"].value) or bad_date(f["expiry_date"].value):
        return *gap, fix, both
    start, end = min(printed_dates(f["mfg_date"].value)[0]), max(printed_dates(f["expiry_date"].value)[0])
    if (end[0], end[1], end[2] or 31) < start:
        return FIX, "The expiry or use by date is before the manufacture or packing date.", fix, both
    return OK, "Both dates found.", None, both


@rule("fs-allergens", "Allergen line", "FS", "Regulation 5(14)", 1, "“Contains ...” लाइन में सभी एलर्जी वाली सामग्री होनी चाहिए।")
def allergens(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    if p.food_kind == "single":
        return NA, "Not needed when the product is itself the allergen, or is a raw farm product."
    if f["ingredients"].status != "found":
        return CHECK, "We need a clear ingredient list to check allergens."
    text = ingredient_text(f)
    need = allergens_in(text)
    sulphite = re.search(INS + r"22[0-8]\b|sul(?:ph|f)ites?|sulphur dioxide", text, re.I)
    if sulphite and p.sulphite == "yes":
        need["Sulphite"] = sulphite[0]
    line = re.split(r"\bmay contain", f["allergens"].value, flags=re.I)[0] if f["allergens"].status != "missing" else ""
    fix = f"Contains {', '.join(need)}" if need else None
    both = ["allergens", "ingredients"]
    if need and f["allergens"].status == "unsure":
        return CHECK, f"The ingredients mean the label should say “{fix}”. We are not sure about the “{FIELDS['allergens']}”.", fix, both
    if not line.strip() and need:
        if f["allergens"].status == "missing" and not (p.all_sides or f["allergens"].by_user):
            return CHECK, f"The ingredients mean the label should say “{fix}”. It is not on the sides you uploaded.", fix, both
        return FIX, f"There is no “Contains” line, but the ingredients include {', '.join(f'{w} ({n})' for n, w in need.items())}.", fix, both
    lacking = {n: w for n, w in need.items() if not re.search(DECLARED.get(n, "sul(?:ph|f)ite"), line, re.I)}
    named = {n: w for n, w in lacking.items() if n in ALLERGENS and re.search(ALLERGENS[n], line, re.I)}
    if missing := {n: w for n, w in lacking.items() if n not in named}:
        return FIX, f"The allergen line leaves out {', '.join(f'{n} (from {w})' for n, w in missing.items())}.", fix, both
    if named:
        return CHECK, f"The regulation asks for the word {', '.join(f'“{n}”' for n in named)}, and your line uses a different word.", fix, both
    if sulphite and not p.sulphite:
        return CHECK, "Your ingredients include a sulphite. At 10 mg per kg or more, the allergen line must name it. Your supplier or lab can tell you how much there is."
    if not need:
        return NA, "No listed allergens seen in the ingredients."
    return OK, f"The allergen line covers {', '.join(need)}.", None, both


@rule("fs-height", "Letter height: other food details", "FS", "Regulation 6(3), Table I", 3, "बाकी जानकारी के अक्षर भी तय न्यूनतम ऊँचाई के होने चाहिए।")
def fs_height(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    a = areas(p)
    keys = ["name", "ingredients", "allergens", "nutrition", "maker", "licence", "batch", "mfg_date"]
    return heights(f, a and a["fs"], FS_HEIGHTS, [k for k in keys if not p.stamped(k)])


CLAIMS = [
    (r"no refined sugar", r"\bsugar\b"),
    (r"no (?:added )?(?:msg|ajinomoto|monosodium glutamate)|msg[- ]free", r"\bmonosodium glutamate|\bmsg\b|" + INS + r"62[0-5]\b"),
    (r"(?:no|zero|without) (?:added )?palm oil|palm[- ]?oil[- ]free", r"\bpalm(?:olein)?\b"),
    (r"no onion|onion[- ]free|\bjain\b", r"\bonions?\b"), (r"no garlic|garlic[- ]free|no onion\W+(?:and |or |& ?)?garlic|\bjain\b", r"\bgarlic\b"),
    (r"no (?:added |artificial )+flavou?rs?", r"\b(?:artificial|nature[- ]identical) flavou?r\w*"),
    (r"no (?:added |artificial )*sweeteners?", r"\bsweeteners?\b|\bsucralose|\baspartame|\bacesulfame|\bsaccharin|" + INS + r"95\d\b"),
    (r"\bnut[- ]free", ALLERGENS["Nut"]), (r"\bsoya?[- ]free", ALLERGENS["Soy"]), (r"no (?:added )?salt|salt[- ]free|unsalted", r"\bsalt\b"),
    (r"(?:no|zero|0 ?%|without) added sugar|sugar[- ]?free", r"\b(sugar|jaggery|honey|glucose|fructose|dextrose|invert syrup|gur)\b"),
    (r"no (?:added )?preservatives?|preservative[- ]free", r"\bpreservatives?\b|" + INS + r"2[0-8]\d\b"),
    (r"no (?:added |artificial )*colou?rs?", r"\bcolou?rs?\b|" + INS + r"1\d\d[a-z]?\b"),
    (r"gluten[- ]free", ALLERGENS["Wheat"] + "|" + ALLERGENS["Barley"] + r"|\brye\b"),
    (r"\bvegan\b|plant[- ]based|dairy[- ]free", ALLERGENS["Milk"] + r"|\bhoney\b|" + NONVEG),
    (r"\begg[- ]?(?:less|free)\b", r"\beggs?\b(?![- ]?free)|\balbumen\b"),
    (r"100 ?% natural|all natural|no (?:additives|chemicals)|chemical[- ]free", INS + r"\d{3}"),
    (r"100 ?% (?:whole ?wheat|atta)|no maida", r"\bmaida\b|refined wheat flour"),
]


@rule("fs-claims", "Claims that contradict the label", "FS", "Regulation 4(3)", 2, "दावे सामग्री से उलटे नहीं होने चाहिए।")
def claims(f, p):
    if p.category != "food":
        return NA, NOT_FOOD
    text, full = f["claims"].value, ingredient_text(f)
    body = re.sub(NOT_ALLERGEN, " ", full, flags=re.I)
    if not text.strip():
        return NA, "We saw no claims such as “No added sugar”."
    if f["ingredients"].status != "found":
        return CHECK, "We need a clear ingredient list to compare with your claims."
    for claim, clash in CLAIMS:
        if (c := re.search(claim, text, re.I)) and (i := re.search(clash, full if "palm" in clash else body, re.I)):     # "oil (palm)" is cut from the allergen text
            return CHECK, f"The label says “{c[0]}”, but the ingredients list {i[0].lower()}. Ask your lab or a label expert whether you can keep it.", f"Remove “{c[0]}”, or change the recipe", ["claims", "ingredients"]
    return OK, "We saw no claim that clashes with the ingredients. We do not check whether claims are proven."


# ---------- small additions ----------

@rule("lm-dot", "Cosmetics colour dot", "LM", "Rule 6(8)", 2, "साबुन, शैम्पू और कॉस्मेटिक पर हरा या लाल/भूरा बिंदु होना चाहिए।")
def dot(f, p):
    if p.category != "cosmetic":
        return NA, "Only soaps, shampoos, toothpastes, cosmetics and toiletries need this."
    fix = "Green dot (vegetarian origin) or red or brown dot (non-vegetarian origin) at the top of the front panel"
    return absent(f, p, "veg_mark", "The colour dot", fix) or (OK, f"Found a {f['veg_mark'].value} dot. Make sure it is at the top of the front panel.")


# ---------- engine ----------

def sticker(r, pack):
    """Advice when the packs are already printed."""
    if r["law"] == "FS":
        return "The FSSAI text we read does not mention stickers. Ask FSSAI or a labelling expert before you use one."
    if pack.imported:
        return "Imported packs may carry an added label for required details (Rule 6(9))."
    if r["id"] == "lm-mrp":
        return "A sticker may only lower the MRP, and it must not cover the printed MRP (Rule 6(3)). It cannot add or correct anything else."
    return "You cannot use a sticker to add or change this (Rule 6(3)). Correct the artwork, and get advice before selling the packs you have."


def exempt(f):
    """Legal Metrology limits by pack size: rules 3 and 26."""
    q = quantity(f["net_quantity"].value) if f["net_quantity"].status == "found" else None
    if q and q[0] in ("g", "ml"):
        if q[1] <= 10:
            return "Packs of 10 g or 10 ml and under are exempt (Rule 26). This does not apply to pan masala or tobacco."
        if q[1] > 25000:
            return "Packs over 25 kg or 25 L are outside these rules (Rule 3)."


def scaled(x, pack):
    """Turn photo fractions into mm by assuming the pack fills the photo from top to bottom."""
    if not x.estimated:
        return x
    mm = lambda v: v * pack.height if v is not None and pack.height else None
    return x.model_copy(update={"height_mm": mm(x.height_mm), "clear": [mm(v) for v in x.clear] if x.clear and pack.height else None})


def run(f, pack):
    """Run every rule. A check that crashes or returns nonsense becomes 'Please check', never OK."""
    f = {k: scaled(f.get(k) or Reading(), pack) for k in FIELDS}
    for x in f.values():      # no label has a 40-digit number, and very long ones make the number patterns slow
        x.value = re.sub(r"[\d,.]{40,}", lambda m: m[0][:40], x.value)
    skip, results = exempt(f), []
    for r in RULES:
        try:
            out = (NA, skip) if skip and r["law"] == "LM" else r["fn"](f, pack)
            if out[0] not in (OK, FIX, CHECK, LATER, NA):
                raise ValueError(out)
        except Exception:
            out = (CHECK, "This check could not run. Please check it yourself.")
        status, message, fix, fields = (*out, None, None)[:4]
        results.append({
            **{k: r[k] for k in ("id", "title", "clause", "weight", "hi")}, "law": LAWS[r["law"]][0], "url": LAWS[r["law"]][1],
            "status": status, "message": message, "fix": None if status in (OK, NA) else fix,
            "fields": fields or USES[r["id"]], "sticker": sticker(r, pack) if status == FIX else None,
        })
    return sorted(results, key=lambda r: ([FIX, CHECK, LATER, OK, NA].index(r["status"]), r["weight"]))


USES = {
    "lm-name": ["name"], "lm-maker": ["maker"], "lm-origin": ["country"], "lm-quantity": ["net_quantity"], "lm-date": ["mfg_date"], "lm-mrp": ["mrp"],
    "lm-unit-price": ["unit_price"], "lm-care": ["care"], "lm-height": [], "lm-space": ["net_quantity"], "fs-name": ["name"], "fs-ingredients": ["ingredients"],
    "fs-nutrition": ["nutrition"], "fs-veg": ["veg_mark"], "fs-additives": ["ingredients"], "fs-maker": ["maker"], "fs-licence": ["licence"], "fs-batch": ["batch"],
    "fs-dates": ["mfg_date", "expiry_date"], "fs-allergens": ["allergens"], "fs-height": [], "fs-claims": ["claims"], "lm-dot": ["veg_mark"],
}
