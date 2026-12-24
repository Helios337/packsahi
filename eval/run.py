"""Planted-error test. Every label is drawn, read from its PDF bytes and checked by the same code the app uses.

python eval/run.py            scores two readers on every label:
                                keywords: what the app uses without an AI key
                                perfect:  names every field correctly, to test the rules and measuring on their own
python eval/run.py --ai       adds the configured AI model (needs OPENROUTER_API_KEY)
python eval/run.py --unseen   adds the label kept apart until the rules were finished
"""
import json
import pathlib
import sys
from collections import Counter
from multiprocessing import Pool

ROOT = pathlib.Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
import make_labels as L  # noqa: E402

KEYS = {"name": "name", "net_quantity": "qty", "mrp": "mrp", "unit_price": "usp", "maker": "maker", "care": "care", "mfg_date": "mfg", "expiry_date": "exp", "best_before": "best",
        "batch": "batch", "ingredients": "ingredients", "allergens": "allergens", "licence": "licence", "claims": "claims"}


def truth(spec):
    """What a perfect reader would return for this label."""
    out = {k: spec[v] for k, v in KEYS.items() if spec[v]}
    if spec["nutrition"]:
        out["nutrition"] = "\n".join([spec["nutrition_head"], *(c for row in [spec["columns"], *spec["nutrition"]] for c in row if c), spec["serving"]])
    return {**out, "veg_mark": spec["mark"] or "none"}


def one(job):
    import cv2
    cv2.setNumThreads(1)
    from app import read, rules
    modes, layout, error, spec, rule = job
    sides, real_ai, out = read.load([("label.pdf", L.draw(spec, layout))]), read.ai_read, {}
    for mode in modes:
        ai = {"perfect": lambda sides, marks: truth(spec), "keywords": lambda sides, marks: None, "ai": real_ai}[mode]
        fields = {k: rules.Reading(**v) for k, v in read.name_fields(sides, ai)["fields"].items()}
        results = {r["id"]: r for r in rules.run(fields, rules.Pack(**L.PACKS[layout]))}
        out[mode] = layout, error, rule, results.get(rule, {}).get("status"), [(k, r["status"], r["message"]) for k, r in results.items() if r["status"] in ("fix", "check")]
    return out


def score(mode, out):
    summary = {}
    for group, names in (("seen", list(L.PRODUCTS)), ("unseen", ["sachet"])):
        planted = [o for o in out if o[1] and o[0] in names]
        clean = [o for o in out if not o[1] and o[0] in names]
        if not planted:
            continue
        said = Counter("missed" if o[3] not in ("fix", "check") else o[3] for o in planted)
        summary[group] = {"planted": len(planted), "fix": said["fix"], "check": said["check"], "missed": said["missed"], "clean_labels": len(clean),
                          "false_fix": sum(s == "fix" for o in clean for _, s, _ in o[4]), "asked_on_clean": sorted({k for o in clean for k, s, _ in o[4] if s == "check"})}
        print(f"\n{mode}, {group}: {summary[group]}")
        for o in planted:
            other = [(k, m[:90]) for k, s, m in o[4] if s == "fix" and k != o[2]]
            if o[3] not in ("fix", "check"):
                print("  MISSED", o[0], "|", o[1], "|", o[2], "said", o[3])
            if other and "-v" in sys.argv:
                print("  also", o[0], "|", o[1], "->", other)
        for o in clean:
            print("  clean", o[0], [(k, s, m[:70]) for k, s, m in o[4]])
    return summary


def main():
    modes = ["keywords", "perfect"] + ["ai"] * ("--ai" in sys.argv)
    products = {**L.PRODUCTS, **({"sachet": L.UNSEEN} if "--unseen" in sys.argv else {})}
    jobs = [(modes, n, None, s, None) for n, s in products.items()] + [(modes, n, e, edit(s), rule) for n, s in products.items() for e, edit, rule in L.ERRORS]
    assert all(job[3] != products[job[1]] for job in jobs if job[2]), "a planted mistake changed nothing"
    with Pool(5) as pool:
        out = pool.map(one, jobs, chunksize=2)
    path = ROOT / "eval" / "results.json"
    saved = json.loads(path.read_text()) if path.exists() else {}
    for m in modes:
        new = score(m, [o[m] for o in out])
        # The first run on the kept-apart label is the honest one. Later runs never replace it.
        saved[m] = {**new, **{k: v for k, v in saved.get(m, {}).items() if k == "unseen"}}
    path.write_text(json.dumps(saved, indent=1))


if __name__ == "__main__":
    main()
