import asyncio
import copy
import inspect
import json
import pathlib
import sys
import time
import tracemalloc

import cv2
import numpy as np
import onnxruntime
import pytest
from fastapi.testclient import TestClient
from rapidocr.ch_ppocr_det.utils import DetPreProcess

ROOT = pathlib.Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
import make_labels as L  # noqa: E402
from app import builder, main, measure, read, rules as R  # noqa: E402
from run import truth  # noqa: E402

FOOD = {"category": "food", "shape": "pouch", "height": 180, "width": 130}
SIZES = {"net_quantity": 3, "mrp": 3, "expiry_date": 3, "care": 3, "veg_mark": 8}


def facts(spec=L.SNACK, **changes):
    values = {**truth(spec), **changes}
    f = {k: R.Reading(value=v, status="found", height_mm=SIZES.get(k, 1.6)) if v and v != "none" else R.Reading(status="missing") for k, v in values.items()}
    f = {k: f.get(k) or R.Reading(status="missing") for k in R.FIELDS}
    f["net_quantity"].clear = [9, 9, 9, 9]
    return f


def check(f, **pack):
    return {r["id"]: r for r in R.run(copy.deepcopy(f), R.Pack(**{**FOOD, **pack}))}


def test_clean_label_has_no_problem():
    got = check(facts())
    assert {r["status"] for r in got.values()} <= {"ok", "na"}, [(k, r["message"]) for k, r in got.items() if r["status"] not in ("ok", "na")]


# rule, the field it depends on, a wrong value, pack details that make the rule apply
CASES = [
    ("lm-name", "name", "", {"category": "other"}), ("lm-maker", "maker", "Made by us", {"category": "other"}), ("lm-origin", "country", "", {"category": "other", "imported": True}),
    ("lm-quantity", "net_quantity", "Net quantity: 80 g approx.", {}), ("lm-date", "mfg_date", "", {"category": "other"}), ("lm-mrp", "mrp", "MRP Rs. 120.00", {}),
    ("lm-unit-price", "unit_price", "Rs. 1.20 per g", {}), ("lm-care", "care", "Consumer care: call us", {}), ("fs-name", "name", "", {}), ("fs-ingredients", "ingredients", "", {}),
    ("fs-nutrition", "nutrition", "", {}), ("fs-veg", "veg_mark", "brown", {}), ("fs-additives", "ingredients", "Ingredients: Water, Sugar, INS 202.", {}), ("fs-maker", "maker", "", {}),
    ("fs-licence", "licence", "Lic. No. 123", {}), ("fs-batch", "batch", "", {}), ("fs-dates", "expiry_date", "", {}), ("fs-allergens", "allergens", "Contains Soy.", {}),
    ("fs-claims", "claims", "No added sugar", {}), ("lm-dot", "veg_mark", "", {"category": "cosmetic"}),
]


@pytest.mark.parametrize("rule,field,wrong,pack", CASES)
def test_rule_notices_wrong_and_asks_when_unsure(rule, field, wrong, pack):
    assert check(facts(**{field: wrong}), **pack)[rule]["status"] in ("fix", "check")
    unsure = facts()
    unsure[field] = R.Reading()
    assert check(unsure, **pack)[rule]["status"] != "ok"


@pytest.mark.parametrize("rule,field,pack", [(c[0], c[1], c[3]) for c in CASES if c[0] not in ("fs-additives", "fs-claims")])
def test_an_unsure_detail_is_named_so_the_page_can_ask_about_it(rule, field, pack):
    headings = {"licence": "LICENSE NO.", "net_quantity": "NET WEIGHT :", "care": "FOR FEEDBACK CONTACT:", "expiry_date": "EXPIRY DATE:", "mrp": "MRP Rs."}
    for value, heard in ((facts()[field].value or "India", True), ("", False), (headings.get(field, ""), False)):
        f = facts()
        f[field] = R.Reading(value=value)
        got = check(f, **pack)[rule]
        assert got["status"] == "check" and f"“{R.FIELDS[field]}”" in got["message"]
        # the allergen line has its own wording, and an empty one is asked about in the same words
        assert rule == "fs-allergens" or ("could not" not in got["message"]) == heard, got["message"]


def test_every_rule_has_a_wrong_case():
    assert {c[0] for c in CASES} | {"lm-height", "lm-space", "fs-height"} == {r["id"] for r in R.RULES}


@pytest.mark.parametrize("rule,field", [("lm-height", "mrp"), ("fs-height", "ingredients")])
def test_small_letters(rule, field):
    f = facts()
    assert check(f)[rule]["status"] == "ok"
    f[field].height_mm = .7
    assert check(f)[rule]["status"] == "fix"
    assert check(f, height=None)[rule]["status"] == "check"


def test_unmeasured_letters_are_not_a_pass():
    f = facts()
    f["ingredients"].height_mm = None
    assert check(f)["fs-height"]["status"] == "check"


def test_pdf_with_lost_letters():
    """Some PDFs lose joined letters such as "ff". The detail must still be found, using the PDF's own text."""
    side = read.Side(read.np.zeros((9, 9, 3), "uint8"), [[(w, 0, 0, 1, 1) for w in "Ingredients: Pu\u02fded rice, Sugar, Milk solids, Iodised salt.".split()]], True, .1, 1)
    side_number, words = read.locate("Ingredients: Puffed rice, Sugar, Milk solids, Iodised salt.", [side])
    assert side_number == 0 and len(words) == 8


def test_crowded_net_quantity():
    f = facts()
    f["net_quantity"].clear = [1, 9, 9, 9]
    assert check(f)["lm-space"]["status"] == "fix"


def test_crashed_check_is_never_ok(monkeypatch):
    def crash(f, p):
        raise ZeroDivisionError
    monkeypatch.setattr(R, "RULES", [{**r, "fn": crash if n % 2 else lambda f, p: ("fine", "")} for n, r in enumerate(R.RULES)])
    assert {r["status"] for r in check(facts()).values()} == {"check"}


def test_empty_reading_is_never_ok():
    assert not [k for k, r in check({}).items() if r["status"] == "ok"]


def test_food_rules_replace_general_ones():
    food, other = check(facts()), check(facts(), category="other")
    assert food["lm-maker"]["status"] == food["lm-date"]["status"] == "na"      # Rule 6(1)(a) and (d) leave food to FSSAI
    assert all(r["status"] == "na" for k, r in other.items() if k.startswith("fs-"))


@pytest.mark.parametrize("rule,group,changes", [
    ("fs-batch", "batch", {"batch": "Batch No.:"}), ("fs-batch", "batch", {"batch": "B. No. see crimp"}), ("lm-mrp", "mrp", {"mrp": "MRP Rs. (incl. of all taxes)"}), ("lm-unit-price", "mrp", {"unit_price": "USP Rs. per g"}),
    ("fs-dates", "dates", {"mfg_date": "MFD:", "expiry_date": "EXP:"}), ("fs-dates", "dates", {"expiry_date": "EXP: see crimp"}),
])
def test_a_heading_with_no_value_is_asked_about_until_it_is_stamped_later(rule, group, changes):
    assert check(facts(**changes))[rule]["status"] == "check"
    assert check(facts(**changes), later=[group])[rule]["status"] == "later"


def test_a_batch_code_of_letters_only_is_fine():
    assert check(facts(batch="Lot AB"))["fs-batch"]["status"] == "ok"


def test_printed_later_and_missing_sides():
    assert check(facts(batch=""), later=["batch"])["fs-batch"]["status"] == "later"
    assert check(facts(batch=""), all_sides=False)["fs-batch"]["status"] == "check"


@pytest.mark.parametrize("text,mrp,amount", [("80 g", 120, ("1.50", "g")), ("2 kg", 300, ("150.00", "kg")), ("750 ml", 260, ("0.35", "ml")), ("1.5 L", 90, ("60.00", "litre"))])
def test_unit_price(text, mrp, amount):
    q = R.quantity(text)
    assert tuple(map(str, R.unit_price(mrp, q[0], q[1])))[:2] == amount


@pytest.mark.parametrize("text", ["98160 00456", "+91-7069014141", "1800 425 444 444", "1800 000 1234", "07422 400 987", "0422 4000123", "+91 22 6666 1234", "(022) 2345 6789"])
def test_phone_numbers(text):
    assert R.re.search(R.PHONE, f"Consumer care, Mandsaur 458001. {text}, care@a.example")


def test_pin_code_is_not_a_phone_number():
    assert not R.re.search(R.PHONE, "Plot 14, Darbhanga, Bihar - 846004. Lic. No. 10426999000123")


@pytest.mark.parametrize("item", ["E211", "E 211", "E-211", "INS 211"])
def test_e_numbers_count_as_additives(item):
    """Many Indian packs print E numbers. A bare one was passed over with "No additives seen"."""
    assert check(facts(ingredients=f"Ingredients: Raw mango, Mustard oil, Salt, {item}."))["fs-additives"]["status"] == "fix"
    assert check(facts(ingredients=f"Ingredients: Raw mango, Mustard oil, Salt, Preservative ({item})."))["fs-additives"]["status"] == "ok"
    assert check(facts(ingredients=f"Ingredients: Raw mango, Salt, Sodium benzoate ({item}).", claims="No preservatives"))["fs-claims"]["status"] == "check"


def test_e_numbers_in_the_other_checks():
    assert check(facts(ingredients="Ingredients: Sugar, Water, Colour (E120).", allergens="", veg_mark="green"))["fs-veg"]["status"] == "fix"
    assert check(facts(ingredients="Ingredients: Raw mango, Salt, Preservative (E224).", allergens="Contains Milk."))["fs-allergens"]["status"] in ("fix", "check")
    assert check(facts(ingredients="INGREDIENTS:WATER, SUGAR, IODISED SALT, ACIDITYREGULATOR-E260, STABILIZERS - E1422, E415."))["fs-additives"]["status"] == "ok"
    for text in ("Vitamin E 400 mg", "Vitamin E 100 IU", "Milk solids 200 g"):
        assert check(facts(ingredients=f"Ingredients: Sugar, Water, {text}."))["fs-additives"]["status"] == "na", text


FOUND = {"mfg_date": "Mfg. Date: 04/11/26", "expiry_date": "Use by 03/05/27"}


# Wordings that once got a wrong all-clear
@pytest.mark.parametrize("rule,changes", [
    ("fs-dates", {"expiry_date": "Use by 03/05/26"}), ("fs-dates", {"expiry_date": "Expiry Date: 31/02/27"}), ("fs-dates", {"expiry_date": "Use by 04/13/2027"}), ("fs-dates", {"expiry_date": "EXP: see crimp"}),
    ("fs-dates", {"expiry_date": "Use by: DD/MM/YY"}), ("fs-dates", {"expiry_date": "Expiry: 6 months"}), ("fs-dates", {"mfg_date": "Mfg. Date:"}), ("fs-dates", {"mfg_date": "Pkd: 45/11/26"}),
    ("fs-dates", {"mfg_date": "Pkd. DEC 2026", "expiry_date": "Exp. 30 NOV 2026"}), ("lm-mrp", {"mrp": "MRP Rs. 00.00 (inclusive of all taxes)"}),
    ("lm-quantity", {"net_quantity": "Net wt. 80 g when packed"}), ("lm-quantity", {"net_quantity": "Net Quantity: 80 g ± 5 g"}), ("lm-quantity", {"net_quantity": "Net Quantity: up to 80 g"}),
    ("fs-licence", {"licence": "Lic. No. 00000000000000"}), ("fs-licence", {"licence": "Lic. No. 10012345000123, Mktd by Lic. No. 1001234500012"}),
    *[("fs-veg", {"veg_mark": "green", "ingredients": f"Ingredients: Rice, {x}, Salt."}) for x in ("Fish oil", "Animal fat", "Animal rennet", "Collagen peptides", "Bone broth powder", "Keema", "Duck", "Shellfish extract")],
    *[("fs-allergens", {"allergens": "", "ingredients": f"Ingredients: Rice, {x}, Salt."}) for x in ("Chhena", "Bread crumbs", "Moongphali", "Tree nuts", "Tofu")],
    *[("fs-claims", {"claims": c, "ingredients": f"Ingredients: Rice, {x}, Spices."}) for c, x in [
        ("No MSG", "Flavour enhancer (INS 621)"), ("No palm oil", "Palmolein oil"), ("Palm oil free", "Edible vegetable oil (palm)"), ("No onion no garlic", "Garlic powder"), ("Jain friendly", "Onion"),
        ("No artificial flavours", "Artificial flavouring substances"), ("No artificial sweeteners", "Sweetener (INS 951)"), ("No refined sugar", "Sugar"), ("0% added sugar", "Glucose syrup"),
        ("No chemicals", "Preservative (INS 211)"), ("Nut free", "Cashew"), ("Soy free", "Soya lecithin"), ("No added salt", "Iodised salt")]],
])
def test_real_wordings_that_are_wrong(rule, changes):
    assert check(facts(**{**FOUND, **changes}))[rule]["status"] in ("fix", "check")


@pytest.mark.parametrize("rule,changes", [
    *[("fs-dates", {"mfg_date": m, "expiry_date": e}) for m, e in [("MFD 04/11/26", "EXP: 03 MAY 2027"), ("PKD: NOV 2026", "Use by: NOV 2026"), ("Mfg 04-11-2026", "Expiry 03.05.2027"), ("Pkd 11/2026", "Exp 05/27"),
        ("Packed on 04NOV26", "Best before 03MAY27"), ("MFD 04/11/26 EXP 03/05/27", "MFD 04/11/26 EXP 03/05/27"), ("Mfd. 2026-11-04", "Exp. 2027-05-03"), ("Mfg Date & Time: 04/11/26 14:32", "Use by Sept. 2027")]],
    ("fs-allergens", {"allergens": "", "ingredients": "Ingredients: Rice, Butter beans, Salt."}), ("fs-allergens", {"allergens": "", "ingredients": "Ingredients: Rice, Refined soybean oil, Moong dal."}),
    *[("fs-veg", {"veg_mark": "green", "ingredients": f"Ingredients: Rice, {x}, Salt."}) for x in ("Oyster mushroom", "Vegetable gelatine (agar)", "Vegetarian chicken style flavour", "Microbial rennet")],
    *[("fs-claims", {"claims": c, "ingredients": f"Ingredients: Rice, {x}, Spices."}) for c, x in [("No palm oil", "Sunflower oil"), ("No MSG", "Salt"), ("Made with onion and garlic", "Garlic"), ("No refined sugar", "Jaggery")]],
    ("fs-licence", {"licence": "Lic. No. 20012345000123. Call 98000 00000"}),
])
def test_real_wordings_that_are_fine(rule, changes):
    assert check(facts(**{**FOUND, **changes}))[rule]["status"] in ("ok", "na")


def test_builder_text_passes_the_checker():
    pack = R.Pack(**FOOD)
    out = builder.build(builder.Product(
        pack=pack, name="Roasted makhana", quantity="80 g", mrp="120", maker="Tikkar Tales Foods Pvt. Ltd., Plot 14, Bela Industrial Area, Darbhanga, Bihar - 846004",
        care="The Manager, Tikkar Tales Foods, Plot 14, Bela, Darbhanga 846004. Phone: 1800 000 1234. Email: care@tikkartales.example", licence="10426999000123",
        ingredients="Foxnut (Makhana) (78%), Palmolein oil, Milk solids, Salt, Acidity regulator (INS 330)", serving=30,
        nutrition={"Protein (g)": 9, "Carbohydrate (g)": 68, "Total sugars (g)": 3.1, "Added sugars (g)": 2.4, "Total fat (g)": 15.3, "Saturated fat (g)": 6.8, "Trans fat (g)": 0, "Cholesterol (mg)": 1, "Sodium (mg)": 610}))
    assert out["warnings"] == []
    text = {line["key"]: line["text"] for line in out["lines"]}
    assert text["allergens"] == "Contains Milk." and "1.50 per g" in text["unit_price"] and "[" in text["dates"]
    f = {k: R.Reading(value=v, status="found") for k, v in text.items() if k in R.FIELDS and "[" not in v}
    results = {r["id"]: r for r in R.run(f, pack)}
    assert all(results[k]["status"] == "ok" for k in ("lm-quantity", "lm-mrp", "lm-unit-price", "lm-care", "fs-ingredients", "fs-nutrition", "fs-additives", "fs-allergens", "fs-licence", "fs-maker")), \
        [(k, r["status"], r["message"]) for k, r in results.items()]


def test_builder_warns_about_a_short_licence_and_an_address_without_a_pin():
    said = lambda **typed: " ".join(w["message"] for w in builder.build(builder.Product(pack=R.Pack(**FOOD), **typed))["warnings"])
    assert "We read 4." in said(licence="1234")
    assert "PIN code" in said(maker="Asha Foods, Pune") and "PIN code" not in said(maker="Asha Foods, 12 MG Road, Pune 411001") and "PIN code" not in said()


@pytest.mark.parametrize("mrp, shown", [("60", "60.00"), ("Rs 60/-", "60.00"), ("60/-", "60.00"), ("₹1,200.50", "1200.50"), ("sixty", "[price]"), ("0", "[price]"), ("9" * 60, "[price]"), ("", "[price]")])
def test_builder_reads_a_price_the_way_people_write_it(mrp, shown):
    out = builder.build(builder.Product(pack=R.Pack(**FOOD), quantity="100 g", mrp=mrp))
    assert f"MRP Rs. {shown} " in next(l["text"] for l in out["lines"] if l["key"] == "mrp")
    assert any("We could not read" in w["message"] for w in out["warnings"]) is (shown == "[price]" and mrp != "")


@pytest.mark.parametrize("box, typed", [("quantity", "100"), ("mrp", "sixty"), ("licence", "1234567890123"), ("maker", "Asha Foods, Pune"), ("care", "Asha, Pune 411001"), ("ingredients", "Mango, Salt, INS 211")])
def test_a_builder_warning_names_the_box_it_is_about(box, typed):
    page = (ROOT / "web/index.html").read_text().split('id="builder"')[1].split("</form>")[0]
    given = {"name": "Mango pickle", "quantity": "100 g", "mrp": "60", box: typed}
    assert [w["field"] for w in builder.build(builder.Product(pack=R.Pack(**FOOD), **given))["warnings"]] == [box]
    assert f'name="{box}"' in page


def test_builder_says_when_the_quantity_has_no_unit():
    said = lambda q: [w["message"] for w in builder.build(builder.Product(pack=R.Pack(**FOOD), quantity=q))["warnings"]]
    assert "“100”" in said("100")[0] and said("100 gm") == said("") == []


@pytest.mark.parametrize("seed", ["9", "1,", "(", "INS ", "vegetable oil ", "contains ", "\n ", "emulsifier (", "a@a."])
def test_hostile_text_is_quick(seed):
    f = {k: R.Reading(value=(seed * 6000)[:6000], status="found") for k in R.FIELDS}
    start = time.perf_counter()
    R.run(f, R.Pack(**FOOD))
    assert time.perf_counter() - start < 2


client = TestClient(main.app)


def test_upload_to_results():
    got = client.post("/api/read", files=[("files", ("label.pdf", L.draw(L.SNACK)))]).json()
    assert got["ai"] is bool(main.os.environ.get("OPENROUTER_API_KEY")) and len(got["sides"]) == 2
    line = next(l for l in got["sides"][0]["lines"] if "Net" in l["text"])      # offered to the user when a detail was not found
    assert 0 <= line["box"][0] < line["box"][2] <= 1 and 0 <= line["box"][1] < line["box"][3] <= 1
    results = client.post("/api/check", json={"pack": FOOD, "fields": got["fields"]}).json()["results"]
    assert len(results) == len(R.RULES) and not [r for r in results if r["status"] == "fix"]


@pytest.mark.parametrize("data,code", [(b"hello", 400), (b"", 400), (b"x" * (main.MAX_FILE + 1), 413)])
def test_bad_files(data, code):
    answer = client.post("/api/read", files=[("files", ("label.pdf", data))])
    assert answer.status_code == code and isinstance(answer.json()["detail"], str)


def test_too_many_reads(monkeypatch):
    monkeypatch.setattr(main, "READS", 1)
    main.recent.clear()
    codes = [client.post("/api/read", files=[("files", ("a.pdf", b"x"))]).status_code for _ in range(2)]
    main.recent.clear()
    assert codes == [400, 429]


def test_ai_failure_falls_back(monkeypatch):
    """A dead AI service must leave a usable reading that asks the user, not an error."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(read.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(read.httpx.ConnectError("down")))
    got = read.read([("label.pdf", L.draw(L.SNACK))])
    assert got["ai"] is False and got["fields"]["mrp"]["value"]


def ai_says(monkeypatch, content, spec=L.SNACK):
    sent = {}

    def post(url, **kw):
        sent.update(kw["json"])
        return read.httpx.Response(200, json={"choices": [{"message": {"content": content}}]}, request=read.httpx.Request("POST", url))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(read.httpx, "post", post)
    return read.read([("label.pdf", L.draw(spec))]), sent


def test_ai_reading(monkeypatch):
    got, sent = ai_says(monkeypatch, json.dumps(truth(L.SNACK)))
    assert got["ai"] and {v["status"] for k, v in got["fields"].items() if k not in ("best_before", "country")} == {"found"}
    pictures = [c for c in sent["messages"][1]["content"] if c["type"] == "image_url"]
    assert len(pictures) == 1 and len(pictures[0]["image_url"]["url"]) < 40_000      # a PDF sends its text and the mark, never the artwork
    assert sent["provider"]["zdr"] is True and sent["provider"]["data_collection"] == "deny"


def test_ai_invention_is_not_trusted(monkeypatch):
    """The label has no expiry date. An AI that makes one up must not turn that into a pass."""
    spec = {**L.SNACK, "exp": ""}
    got, _ = ai_says(monkeypatch, json.dumps({**truth(spec), "expiry_date": "Use by: 01/01/28", "veg_mark": "brown"}), spec)
    assert got["fields"]["expiry_date"]["status"] == got["fields"]["veg_mark"]["status"] == "unsure"
    assert check({k: R.Reading(**v) for k, v in got["fields"].items()})["fs-dates"]["status"] == "check"


@pytest.mark.parametrize("serving, status", [(L.SNACK["serving"], "ok"), ("", "fix")])
def test_a_serving_line_the_ai_left_out_is_not_called_missing(monkeypatch, serving, status):
    """Gemini stopped at the last row of the table. Only a line that is not on the label is a mistake."""
    spec = {**L.SNACK, "serving": serving}
    said = truth(spec)
    said["nutrition"] = said["nutrition"].removesuffix(serving).strip()
    got, _ = ai_says(monkeypatch, json.dumps(said), spec)
    assert check({k: R.Reading(**v) for k, v in got["fields"].items()})["fs-nutrition"]["status"] == status


@pytest.mark.parametrize("content", ["not json", "[]", "null", json.dumps({"mrp": 5, "name": None})])
def test_ai_nonsense(monkeypatch, content):
    got, _ = ai_says(monkeypatch, content)
    assert got["fields"]["mrp"]["value"].startswith("MRP")


def test_samples_match_their_story():
    def results(key):
        s = json.loads((ROOT / "samples" / f"{key}.json").read_text())
        return {r["id"]: r["status"] for r in R.run({k: R.Reading(**v) for k, v in s["reading"]["fields"].items()}, R.Pack(**s["pack"]))}
    broken, fixed, blurry = results("snack-with-mistakes"), results("snack-corrected"), results("blurry-photo")
    assert {k for k, v in broken.items() if v == "fix"} == {"fs-veg", "fs-dates", "fs-allergens", "lm-unit-price"}
    assert set(fixed.values()) <= {"ok", "na"} and "ok" not in blurry.values()
    assert results("imported-bottle")["lm-origin"] == "fix"


def test_a_side_we_can_barely_read_never_proves_that_something_is_missing():
    """The blurry back panel yields one clear line. The AI finds nothing else, and that must not become "missing"."""
    samples = pathlib.Path(__file__).parent.parent / "samples"
    sides = read.load([("front.pdf", (samples / "snack-corrected.pdf").read_bytes())])[:1] + read.load([("back.jpg", (samples / "blurry-photo.jpg").read_bytes())])
    sides[0].words = sides[0].words * 2          # enough text in total, all of it from the front
    got = read.name_fields(sides, lambda sides, marks: {})
    assert not got["sides"][1]["readable"]
    assert "missing" not in {f["status"] for f in got["fields"].values()}


def test_the_page_sends_photos_at_the_size_the_reader_uses():
    assert f"scale = {read.OCR_SIDE} / Math.max" in (pathlib.Path(__file__).parent.parent / "web/app.js").read_text()


def test_the_page_knows_the_messages_it_adds_a_button_to():
    """web/app.js finds these two cards by how their message starts."""
    page, said = pathlib.Path("web/app.js").read_text(), inspect.getsource(R)
    for start in ("Enter the pack height", "Your ingredients include a sulphite"):
        assert f'["{start}"' in page and f'"{start}' in said


def test_reading_stops_when_the_person_leaves(monkeypatch):
    """Through the whole app, because request.is_disconnected() does not work behind its middleware."""
    got, body = [], b'--x\r\nContent-Disposition: form-data; name="files"; filename="1.jpg"\r\n\r\na\r\n--x--\r\n'
    monkeypatch.setattr(main.read, "read", lambda files: got.extend(files) or {})
    messages = iter([{"type": "http.request", "body": body, "more_body": False}])

    async def receive():
        await asyncio.sleep(0)
        return next(messages, {"type": "http.disconnect"})

    async def send(message):
        pass
    headers = [(b"content-type", b"multipart/form-data; boundary=x"), (b"content-length", str(len(body)).encode())]
    asyncio.run(main.app({"type": "http", "method": "POST", "path": "/api/read", "query_string": b"", "headers": headers}, receive, send))
    assert got == []


@pytest.mark.parametrize("high, wide", [(2000, 2000), (2000, 1500), (922, 2000), (1200, 677), (438, 354), (250, 2000), (2000, 20), (40, 40)])
def test_the_text_finder_sees_the_whole_photo_but_never_more_than_it_has_memory_for(high, wide):
    photo, most = np.zeros((high, wide, 3), "uint8"), read.OCR_SIDE ** 2
    usual, ours = DetPreProcess().resize(photo).shape, read.for_finding(photo).shape
    if usual[0] * usual[1] <= most:
        assert ours == usual                     # the size the finder was tested with
    else:
        assert ours[0] % 32 == ours[1] % 32 == 0 and most * .9 < ours[0] * ours[1] < most * 1.05


@pytest.mark.parametrize("high, wide", [(1120, 736), (544, 1120), (1056, 32), (32, 1056)])
def test_the_text_finder_gives_the_same_in_parts_as_in_one_piece(high, wide):
    """The parts only exist to save memory. A strip that sees too little around it would lose text at its edges."""
    photo = np.full((high, wide, 3), 230, "uint8")
    for y in range(25, high, 37):
        cv2.putText(photo, "NET QUANTITY 100 g MRP Rs. 45.00 Best before 6 months", (3, y), cv2.FONT_HERSHEY_SIMPLEX, .8, (40, 20, 90), 2)
    finder = read.ocr_engine().text_det.session
    whole = onnxruntime.InferenceSession(str(finder.files[0]).replace("-part1", ""), providers=["CPUExecutionProvider"])
    expected = whole.run(None, {"x": ((photo.astype("float32") / 255 - .5) / .5).transpose(2, 0, 1)[None]})[0]
    assert expected.max() > .5 and abs(finder(photo) - expected).max() < 1e-4


def test_a_long_pdf_keeps_its_full_detail_without_holding_every_page_in_memory():
    doc = read.pymupdf.open()
    for _ in range(read.MAX_SIDES):
        doc.new_page(width=595, height=842).insert_text((50, 50), "NET QUANTITY: 100 g MRP Rs. 45.00 (incl. of all taxes)")
    sides = read.load([("label.pdf", doc.tobytes())])
    assert sum(v.nbytes for side in sides for v in vars(side).values() if isinstance(v, np.ndarray)) < 10_000_000
    assert read.name_fields(sides, lambda sides, marks: None)["fields"]["net_quantity"]["height_mm"] > 1
    assert sum("gray" in vars(side) for side in sides) == 1
    assert all(side.gray.size > 15_000_000 for side in sides)            # 400 dpi on every page


def test_a_page_drawn_in_bands_is_the_same_page(monkeypatch):
    monkeypatch.setattr(read, "BAND_PIXELS", 300_000)
    page = read.pymupdf.open(ROOT / "samples" / "snack-with-mistakes.pdf")[0]
    whole = page.get_pixmap(dpi=200, alpha=False)
    off = cv2.absdiff(read.draw(page, 200 / 72), np.frombuffer(whole.samples, "uint8").reshape(whole.height, whole.width, 3))
    assert off.max() < 40 and (off > 0).mean() < .001


def test_a_thin_strip_is_still_read_but_not_a_hairline(monkeypatch):
    strip = np.full((12, 900, 3), 235, "uint8")
    cv2.putText(strip, "NET QUANTITY 100 g", (4, 10), cv2.FONT_HERSHEY_SIMPLEX, .35, (30, 20, 40), 1, cv2.LINE_AA)
    assert "100" in " ".join(w[0] for line in read.ocr(strip)[0] for w in line)
    monkeypatch.setattr(read, "ocr_engine", lambda: pytest.fail("this can take 650 MB"))
    assert read.ocr(np.zeros((3, 900, 3), "uint8")) == ([], 0)


def test_a_word_as_large_as_the_page_does_not_use_up_the_memory():
    """Proofs often have DRAFT printed across them."""
    page = np.full((1500, 2000), 255, "uint8")
    cv2.line(page, (100, 1400), (1900, 90), 90, 60)
    tracemalloc.start()
    box = measure.tight(page, [0, 0, 1999, 1499])
    most = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert [round(v / 40) for v in box] == [2, 2, 48, 36] and most < 3 * page.size


def test_grainy_paper_does_not_keep_the_server_busy_for_hours():
    paper = np.clip(np.array([186, 146, 104]) + np.random.default_rng(0).normal(0, 14, (2600, 1900, 1)), 0, 255).astype("uint8")
    cv2.rectangle(paper, (460, 460), (580, 580), (255, 255, 255), -1)        # row 500 is the edge of a strip
    cv2.rectangle(paper, (470, 470), (570, 570), (20, 130, 50), 5)
    cv2.circle(paper, (520, 520), 28, (20, 130, 50), -1)
    start = time.process_time()
    assert measure.find_veg_mark(paper) == ("green", [467, 467, 574, 574])
    assert time.process_time() - start < 10
