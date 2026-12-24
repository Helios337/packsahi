"""Reads photos of real packs and counts how many printed details come back right.

python eval/real_photos.py FOLDER     FOLDER holds <barcode>_<number>.jpg

The photos are from Open Food Facts (CC BY-SA). They show other companies' packs, so they are not in this repository.
The answers below were read from the photos by eye, and only for details that a person can read in them.
"""
import json
import pathlib
import re
import sys
from multiprocessing import Pool

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# barcode: {field: text that must appear in the reading, ignoring spaces and case}
ANSWERS = {
    "8906010500900": {"net_quantity": "22g", "mrp": "5.00", "unit_price": "0.23", "allergens": "wheat", "nutrition": "484", "care": "7069014141", "veg_mark": "green", "ingredients": "tapiocastarch"},
    "8904004403725": {"net_quantity": "40g", "mrp": "10/-", "allergens": "peanut", "nutrition": "21.31", "care": "customercare@haldirams.com", "veg_mark": "green", "ingredients": "cottonseedoil"},
    "8901725118921": {"mrp": "20.00", "unit_price": "0.27", "licence": "10012031000312", "allergens": "soy", "nutrition": "541", "care": "itccares@itc.in", "veg_mark": "green", "ingredients": "maltodextrin"},
    "8906010502232": {"net_quantity": "22g", "unit_price": "0.23", "allergens": "milk", "nutrition": "608", "veg_mark": "green", "ingredients": "mothbeanflour"},
    "8901063139329": {"allergens": "milk", "veg_mark": "green", "nutrition": "energy"},
    "8904004400236": {"allergens": "soy", "nutrition": "554"},
    "8903553601613": {"licence": "11521999000277", "allergens": "mustard", "nutrition": "200", "maker": "empirespices"},
}


def one(job):
    import cv2
    cv2.setNumThreads(1)
    from app import read
    folder, code = job
    files = [(p.name, p.read_bytes()) for p in sorted(pathlib.Path(folder).glob(f"{code}_*.jpg"))][:8]
    fields = read.name_fields(read.load(files), read.ai_read if "--ai" in sys.argv else lambda sides, marks: None)["fields"]
    return code, {k: (want in re.sub(r"\s", "", fields[k]["value"]).lower(), fields[k]["status"], fields[k]["value"][:90]) for k, want in ANSWERS[code].items()}


if __name__ == "__main__":
    with Pool(4) as pool:
        out = pool.map(one, [(sys.argv[1], code) for code in ANSWERS], chunksize=1)
    checks = [(code, k, *v) for code, fields in out for k, v in fields.items()]
    right, sure_wrong = sum(c[2] for c in checks), [c for c in checks if c[3] == "found" and not c[2]]
    for c in checks:
        if not c[2]:
            print("wrong", c[0], c[1], c[3], repr(c[4]))
    print(f"{right} of {len(checks)} details right on {len(out)} packs. Wrong but shown as sure: {len(sure_wrong)}")
    path = ROOT / "eval" / "results.json"
    how = "with AI" if "--ai" in sys.argv else "without AI"
    path.write_text(json.dumps({**json.loads(path.read_text()), "real_photos":
        f"We also read photos of {len(out)} real packs {how}. {right} of {len(checks)} printed details came back right. Of the wrong ones, {len(sure_wrong)} were shown as certain. The rest asked the user to confirm."}, indent=1))
