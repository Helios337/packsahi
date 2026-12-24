"""PackSahi web service: one page, a few JSON endpoints, nothing stored."""
import json
import os
import pathlib
import threading
import time
from collections import defaultdict, deque

from anyio import from_thread, move_on_after
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = pathlib.Path(__file__).parent.parent
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text().splitlines():
        name, _, value = line.partition("=")
        if value.strip() and not name.lstrip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("'\""))

from . import builder, read, rules  # noqa: E402  settings above must load first

MAX_FILE, MAX_BODY = 15_000_000, 45_000_000
READS, WINDOW = 20, 600                  # uploads allowed per address in ten minutes
app = FastAPI(title="PackSahi", docs_url=None, redoc_url=None, openapi_url=None)
recent: dict[str, deque] = defaultdict(deque)
app.add_middleware(GZipMiddleware, compresslevel=5)
busy = threading.Semaphore(2)            # large pages use a lot of memory, so read two uploads at a time


@app.middleware("http")
async def guard(request: Request, call_next):
    size = request.headers.get("content-length", "")
    if request.method == "POST" and not size.isdigit():
        return JSONResponse({"detail": "Send the size of the upload."}, 411)
    if size.isdigit() and int(size) > MAX_BODY:
        return JSONResponse({"detail": "Those files are too large together. Keep the total under 45 MB."}, 413)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def limit(request: Request):
    # shortcut: counts in this process only, move to a shared store if the app runs on more than one machine
    now, seen = time.monotonic(), recent[request.client.host if request.client else "?"]
    while seen and now - seen[0] > WINDOW:
        seen.popleft()
    if len(seen) >= READS:
        raise HTTPException(429, "You have checked many labels in a short time. Wait ten minutes and try again.")
    seen.append(now)
    if len(recent) > 5000:
        for key in [k for k, v in recent.items() if not v or now - v[-1] > WINDOW]:
            del recent[key]


async def left(request):
    with move_on_after(.05):      # request.is_disconnected() always says no behind the middleware above
        while (await request.receive())["type"] != "http.disconnect":
            pass
        return True
    return False


def while_wanted(request, files):
    """Hand over one file at a time, and stop once the person cancels or leaves. Otherwise their next photo waits behind this one."""
    for item in [*files, None]:
        if from_thread.run(left, request):
            raise read.BadFile("Cancelled.")
        if item:
            yield item


@app.post("/api/read")
def read_label(request: Request, files: list[UploadFile]):
    limit(request)
    if not files or len(files) > read.MAX_SIDES:
        raise HTTPException(400, f"Upload between 1 and {read.MAX_SIDES} files.")
    data = []
    for f in files:
        body = f.file.read(MAX_FILE + 1)
        if len(body) > MAX_FILE:
            raise HTTPException(413, f"{f.filename} is over 15 MB.")
        data.append((f.filename or "The file", body))
    with busy:
        try:
            return read.read(while_wanted(request, data))
        except read.BadFile as error:
            raise HTTPException(400, str(error)) from error


class Check(BaseModel):
    pack: rules.Pack
    fields: dict[str, rules.Reading]


@app.post("/api/check")
def check(body: Check):
    return {"results": rules.run(body.fields, body.pack)}


@app.post("/api/build")
def build(body: builder.Product):
    return builder.build(body)


@app.get("/api/about")
def about():
    scores = ROOT / "eval" / "results.json"
    return {
        "rules": [{"title": r["title"], "law": rules.LAWS[r["law"]][0], "url": rules.LAWS[r["law"]][1], "clause": r["clause"], "hi": r["hi"]} for r in rules.RULES],
        "fields": rules.FIELDS, "nutrients": list(rules.NUTRIENTS), "ai": bool(os.environ.get("OPENROUTER_API_KEY")),
        "accuracy": json.loads(scores.read_text()) if scores.exists() else {},
    }


app.mount("/samples", StaticFiles(directory=ROOT / "samples"), name="samples")
app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
