# PackSahi

PackSahi checks a product label before it is printed.
A maker in India uploads the artwork and sees each mistake marked on the label, the rule behind it, and text to copy.

![A mistake shown up close on the label, beside its explanation](docs/3-mistake.png)

## The problem

A small maker often finds a label mistake only after thousands of packs are printed.
The common ones are easy to miss: a green veg mark on a snack that lists egg, a wrong unit price, or no expiry date.
The rules sit in two long documents, and they change with the product and the size of the pack.

## What it does

- **Checks artwork or photos.** Upload a PDF, PNG or JPG of every side, up to 8 sides. Forgot one? Add it later and your answers stay.
- **Shows each mistake on the label.** Pick a result and the label zooms to that spot.
- **Gives the text to use.** Where the right wording can be worked out, you can copy it. Anything unknown stays as a blank.
- **Asks when it is not sure.** An unclear detail becomes "Please check". It never counts as a pass.
- **Compares versions.** Upload the corrected label to see what is fixed, what is left and what is new.
  Your earlier answers stay where the text is the same.
- **Covers packs that are already printed.** It says where a sticker is allowed and where it is not.
- **Writes label text from scratch.** Type the facts and the wording appears, checked by the same rules.
- **Prints a report** for your designer or printer.

There are 23 checks.
They cover the Legal Metrology (Packaged Commodities) Rules 2011 and the FSSAI Labelling and Display Regulations 2020.
Each result names its rule and links to the source.

## Try it on your computer

You need Python 3.12.

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/uvicorn app.main:app --port 8765
```

Then open http://localhost:8765 and pick "Snack pouch with mistakes".

You can also run it in a container.
It needs 512 MB of memory.

```bash
docker build -t packsahi .
```

```bash
docker run --rm -p 8080:8080 packsahi
```

To put it online with [Render](https://render.com), choose New, then Blueprint, and connect this repository.
`render.yaml` picks the free plan.
Photos are slow there, about a minute each in our test, because that plan has a tenth of a processor.
PDFs and the sample labels are quick.
The free plan also sleeps after 15 minutes without visitors, and the next visit then waits about a minute.

### Reading with AI (optional)

The app works without AI, but then it asks you to confirm more details.
To turn AI reading on, copy `.env.example` to `.env` and add an OpenRouter key.
Set a spending limit on that key first.

The app asks OpenRouter to use only providers that do not keep your data.
Some providers may still keep flagged requests for safety review.
To rule those out, choose "ZDR only" at https://openrouter.ai/settings/privacy.

## How it works

1. Software reads the label. A PDF gives its own text, and a photo goes through text recognition on our server.
2. If AI is on, a model says which text is the price, the date, the ingredients and so on. The app then looks for that text on the label. Text it cannot find there is not trusted.
3. Letter heights are measured from the artwork and the size of the pack.
4. Written rules decide each result. AI never decides whether a label passes.

| Part | File |
|---|---|
| Rules | [app/rules.py](app/rules.py) |
| Reading | [app/read.py](app/read.py) |
| Finding text in photos | [app/finder.py](app/finder.py) |
| Measuring | [app/measure.py](app/measure.py) |
| Text builder | [app/builder.py](app/builder.py) |
| Server | [app/main.py](app/main.py) |
| Interface | [web/](web/) |

## How well it works

We drew made-up labels, planted one known mistake at a time, and counted what the checker said.

| Test | Mistakes planted | Named as a mistake | Asked the user to check | Missed | False alarms |
|---|---|---|---|---|---|
| Without AI, 4 labels used while building | 132 | 53 | 79 | 0 | 0 |
| Without AI, 1 label kept apart, first run | 33 | 13 | 20 | 0 | 1 |
| Rules only, given correct text, 4 labels used while building | 132 | 118 | 14 | 0 | 0 |
| Rules only, given correct text, 1 label kept apart, first run | 33 | 29 | 4 | 0 | 1 |

What these numbers do not show:

- The labels are ones we drew, so real artwork will be harder.
- Without AI, the checker asks more often than it decides.
- The label kept apart showed us three faults: a phone number format, lost letters in some PDFs, and a letter height passed without a measurement. We fixed them after that run, so the label no longer counts as unseen.
- Reading with AI has only had the small check below, not the full test.

We also read photos of 7 real packs without AI.
31 of 38 printed details came back right.
None of the wrong ones was shown as certain.
We improved the reader on these same packs, so treat this as a best case.

We then checked the live site with Gemini 3.1 Flash Lite reading our own sample labels.
On two PDFs with 6 planted mistakes, it named all 6 and raised no false alarms.
On the corrected label it raised no mistakes, and asked the user to check one detail.
On the first label turned into a picture, it named all 4 mistakes but raised 1 false alarm.
The AI had left out the serving size line, so the app called that line missing.
We fixed that afterwards.

Run the tests yourself:

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest -q tests
```

```bash
.venv/bin/python eval/run.py
```

## What it does not check

- Whether the facts on the label are true, such as the weight, the recipe or a lab result.
- Special warnings, such as those for caffeine, sweeteners, polyols and MSG.
- Rules outside these two laws, such as BIS marks, drug and cosmetic rules, Agmark, organic logos, state rules and trademarks.
- Food laws of other countries, wholesale packs, food sold loose, and online listings.
- How well the colours and small letters will print.

PackSahi is a pre-print check, not legal advice or an approval.
"Fix first" is our own order, not a legal ranking.
The Hindi notes are a draft that a Hindi speaker has not reviewed yet.

## Your files

The server does not store uploads.
Large files may sit in a temporary file while they are read.
The browser keeps the current label in its own tab, so a reload does not lose your files or answers.
Closing the tab or choosing "New label" removes it.
Without an OpenRouter key, nothing leaves the server.
With a key, the label text goes to the AI service, along with the photo or, for a PDF, a small crop of the veg mark.

## Credits

**Earlier work.** The idea comes from an earlier project by the same author, [artwork-auditor](https://github.com/Helios337/artwork-auditor).
All the code in this repository was written in December 2026, and none was copied from that project.

**AI tools.** Claude Code (Claude Opus 5.6) wrote most of the code, tests and documents under the author's direction.
The app itself can use a model through OpenRouter to read labels.

**Libraries.** FastAPI, Pydantic, PyMuPDF, OpenCV, NumPy, Pillow, RapidOCR, ONNX Runtime and HTTPX.
The fonts are Figtree and Anek Devanagari, both under the SIL Open Font License.

**Test data.** Photos and ingredient lists of real packs came from [Open Food Facts](https://in.openfoodfacts.org/).
Its data is under the Open Database License and its photos are under CC BY-SA.
They show other companies' packs, so they are not in this repository.
Every label in `samples/` is made up.

**Rule texts.**

- [FSSAI Labelling and Display Regulations 2020, compiled](https://www.fssai.gov.in/docs/food-law/regulations/Comp_Labelling_Display_Version_IX_04_12_2026.pdf)
- [Legal Metrology (Packaged Commodities) Rules 2011, amended to 13 February 2026](https://www.khaitanco.com/sites/default/files/2026-03/Legal%20Metrology%20%28Packaged%20Commodities%29%20Rules%202011.pdf)

## Licence

[AGPL-3.0](LICENSE), because PyMuPDF uses it.
