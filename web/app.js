"use strict";
const DEMO = "snack-with-mistakes";
const state = { files: [], previews: [], reading: null, results: [], before: null, mine: new Set(), gone: [], saved: false, sizeFromPdf: false, about: null };
let laid = null;       // what lies on the inspection table: {fields, results}

// Every piece of label text goes through here as text, never as HTML.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node && k !== "list") node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.flat().filter((c) => c != null && c !== false));
  return node;
}

const ICONS = {
  fix: "M8 1l7 13H1zM8 6v4M8 12v.5", check: "M8 1a7 7 0 100 14A7 7 0 008 1zM6 6a2 2 0 114 0c0 1.5-2 1.5-2 3M8 11.5v.5",
  ok: "M8 1a7 7 0 100 14A7 7 0 008 1zM5 8l2 2 4-4", later: "M8 1a7 7 0 100 14A7 7 0 008 1zM8 4v4l3 2", na: "M8 1a7 7 0 100 14A7 7 0 008 1zM5 8h6",
};
function icon(kind) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("class", "icon"); svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  for (const [k, v] of Object.entries({ d: ICONS[kind], fill: "none", stroke: "currentColor", "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round" })) path.setAttribute(k, v);
  svg.append(path);
  return svg;
}

async function api(path, options, call = fetch) {
  let answer;
  try { answer = await call(path, options); } catch { throw new Error("We could not reach the server. Check your connection and try again."); }
  const body = await answer.json().catch(() => null);
  if (answer.ok && body) return body;
  throw new Error(typeof body?.detail === "string" ? body.detail : answer.status === 422 ? "Some details are not valid. Check the numbers you typed." : "Something went wrong on our side. Try again in a minute.");
}
const post = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;

function copyButton(text, words = "Copy") {
  return el("button", { type: "button", className: "copy small", textContent: words, onclick: async (e) => {
    const button = e.currentTarget;
    try { await navigator.clipboard.writeText(text); button.textContent = "Copied"; } catch { button.textContent = "Select and copy"; }
    setTimeout(() => { button.textContent = words; }, 2000);
  } });
}

// ---------- pack details ----------

function showFor(root) {
  const value = (name) => $(`[name=${name}]`, root);
  const food = value("category").value === "food", shape = value("shape").value;
  const shown = { food, box: shape === "box", qr: food || value("category").value === "electronic", imported: value("imported").checked };
  $$("[data-for]", root).forEach((n) => { n.hidden = !shown[n.dataset.for]; });
  $(".width-name", root).textContent = shape === "round" ? "Diameter" : "Width";
  // Many people measure in centimetres, and a pack ten times too small gets an easier letter height.
  const size = ["height", "width", ...(shape === "box" ? ["depth"] : [])].map((n) => Number(value(n).value));
  $(".size-cm", root).textContent = size[0] && size[1] ? `That makes the pack ${size.filter(Boolean).map((mm) => +(mm / 10).toFixed(2)).join(" × ")} cm.` : "";
}

function packFrom(root) {
  const get = (n) => $(`[name=${n}]`, root), number = (n) => (get(n).value ? Number(get(n).value) : null);
  return {
    category: get("category").value, food_kind: get("food_kind").value, shape: get("shape").value, height: number("height"), width: number("width"),
    depth: get("shape").value === "box" ? number("depth") : null, imported: get("imported").checked, all_sides: get("all_sides")?.checked ?? true, qr: get("qr")?.checked ?? false,
    later: $$("[name=later]:checked", root).map((n) => n.value), sulphite: get("sulphite")?.value ?? "",
  };
}

function setPack(pack) {
  const root = $("#pack");
  for (const [k, v] of Object.entries({ category: "food", food_kind: "mixed", shape: "pouch", height: "", width: "", depth: "", imported: false, all_sides: true, qr: false, sulphite: "", ...pack })) {
    const input = $(`[name=${k}]`, root);
    if (input) input[input.type === "checkbox" ? "checked" : "value"] = v ?? "";
  }
  $$("[name=later]", root).forEach((n) => { n.checked = (pack.later || []).includes(n.value); });
  showFor(root);
}

// ---------- choosing files ----------

function show(step) {
  $("#page-check").dataset.step = step;
  for (const s of ["files", "pack", "reading"]) $(`#step-${s}`).hidden = s !== step;
  $("#start").hidden = step === "result";
  $("#result").hidden = step !== "result";
  // Everything after the first screen is one step in the browser's history, so Back returns here instead of leaving the page.
  if ($("#page-check").hidden) return;
  if (step === "files") { if (history.state?.past) history.back(); }
  else if (!history.state?.past) { history.replaceState({ start: true }, ""); history.pushState({ past: true }, ""); }
}

function goBack({ state: at }) {
  const step = $("#page-check").dataset.step;
  if (at?.past && step === "files") return $$("#reopen, #back").find((b) => !b.hidden)?.click();        // Forward
  if (!at?.start || step === "files") return;
  if (step === "reading") return sending.abort();
  if (step === "pack") {
    const { files } = state, pack = packFrom($("#pack"));
    $("#cancel").click();
    $("#reopen").onclick = () => { setPack(pack); addFiles(files); };
    return void ($("#reopen").hidden = false);
  }
  const kept = keepLabel();
  startAgain(!kept);              // when the browser cannot keep the label, the screen for a corrected one still holds it
  $("#back").hidden = false;
}

function addFiles(list) {
  if (!list.length) return;
  const first = !state.files.length;
  state.files.push(...list);
  $("#files").value = "";
  drawFiles();
  if (first) $("#pack-title").focus();
}

function drawFiles() {
  $("#picked").replaceChildren(...state.files.map((f, n) => el("li", {}, el("span", { textContent: f.name }), el("small", { textContent: f.size > 1e6 ? `${(f.size / 1e6).toFixed(1)} MB` : `${Math.ceil(f.size / 1e3)} KB` }),
    el("button", { type: "button", className: "ghost", "aria-label": `Remove ${f.name}`, textContent: "Remove", onclick: () => { state.files.splice(n, 1); drawFiles(); (state.files.length ? $("#pack-title") : $("#files")).focus(); } }))));
  problem("");
  keepFiles();
  $("#reopen").hidden = true;
  $("#pack .size-hint").textContent = state.files.some((f) => !/pdf$/i.test(f.name)) ? "Measure the front of the pack with a ruler. Without a size we cannot check how tall the letters are."
    : "Size decides how tall the letters must be. Leave it blank and we use the size of the PDF page.";
  show(state.files.length ? "pack" : "files");
  state.previews.forEach((p) => p.image && URL.revokeObjectURL(p.image));
  state.previews = state.files.map((f) => ({ name: f.name, image: /pdf$/i.test(f.name) ? null : URL.createObjectURL(f) }));
  if (state.files.length) { laid = null; stage.load(state.previews, true); caption(); }
  else if (state.before) lay(true);
  else demo();
}
function problem(text) { $("#error").textContent = text; $("#error").hidden = !text; if (text) $("#error").scrollIntoView({ block: "nearest" }); }

// The server reads photos at 2000 pixels, so a phone sends that size and not the 5 to 15 MB original.
async function lighter(file) {
  if (file.type !== "image/jpeg") return file;
  try {
    // A photo that lost its end still opens here. It goes as it is, so the server sees that part of the label is gone.
    const bytes = new Uint8Array(await file.arrayBuffer());
    let at = bytes.length - 2;
    while (at > 0 && !(bytes[at] === 0xff && (bytes[at + 1] === 0xd9 || bytes[at + 1] === 0xda))) at--;
    if (bytes[at + 1] !== 0xd9) return file;
    const image = await createImageBitmap(file), scale = 2000 / Math.max(image.width, image.height);
    if (scale >= 1) return file;
    const canvas = el("canvas", { width: Math.round(image.width * scale), height: Math.round(image.height * scale) }), pen = canvas.getContext("2d");
    pen.imageSmoothingQuality = "high";
    pen.drawImage(image, 0, 0, canvas.width, canvas.height);
    image.close();
    return await new Promise((done) => canvas.toBlob((small) => done(small || file), "image/jpeg", .92));
  } catch { return file; }
}

// fetch cannot say how much has been sent, and on a slow connection sending takes longer than reading.
const upload = (path, { body, signal, sent }) => new Promise((done, failed) => {
  const call = new XMLHttpRequest();
  signal.addEventListener("abort", () => { call.abort(); failed(); });
  call.upload.onprogress = (e) => sent(e.loaded / e.total);
  call.upload.onload = () => sent(1);
  call.onload = () => done(new Response(call.response, { status: call.status }));
  call.onerror = failed;
  call.open("POST", path);
  call.send(body);
});

let sending;
async function send(files) {
  const { signal } = sending = new AbortController();
  const photos = files.filter((f) => !/pdf$/i.test(f.name)).length;
  const say = (text) => { if ($("#reading-note").textContent !== text) $("#reading-note").textContent = text; };
  // The free server has a tenth of a processor.
  const promise = photos ? `${many(photos, "photo takes", "photos take")} about ${many(photos, "minute", "minutes")}. Keep this page open.` : "This usually takes less than half a minute. Keep this page open.";
  say(promise);
  show("reading"); scrollTo(0, 0);
  $("#reading-title").focus({ preventScroll: true });
  stage.sweep(true);
  // Photos of different people take turns on the server, so the wait can pass the time we promised.
  let late;
  const shapes = photos < files.length ? " A PDF whose text is saved as shapes also takes about a minute a page." : "";
  const wait = () => { late = setTimeout(() => say(`This is taking longer than usual. The server may be busy with other labels.${shapes} Keep this page open.`), (photos * 60 + 30) * 1000); };
  try {
    const body = new FormData();
    for (const f of files) {
      const small = await lighter(f);
      signal.throwIfAborted();
      if (small.size > 15e6) throw new Error(`${f.name} is over 15 MB.`);
      body.append("files", small, f.name);
    }
    const begun = Date.now();
    return await api("api/read", { body, signal, sent: (part) => {
      if (part < 1) { if (Date.now() - begun > 600) say(`Sending your files: ${Math.floor(part * 10) * 10}%. Keep this page open.`); }
      else if (!late) { say(promise); wait(); }
    } }, upload);
  } finally { clearTimeout(late); }
}

// Answers about the last label still hold where the corrected one says exactly the same. The veg mark is asked again,
// and so is text the user had to correct: we could misread it the same way twice and hide a real change.
function remember(now, old) {
  const plain = (text) => text.toLowerCase().replace(/\s+/g, ""), lines = now.sides.flatMap((s, side) => s.lines.map((l) => ({ ...l, side })));
  return Object.entries(old.fields).filter(([key, was]) => {
    const f = now.fields[key], line = lines.find((l) => plain(l.text) === plain(was.value));
    if (key === "veg_mark" || !was.by_user || was.status !== "found" || f?.status !== "unsure" || !(f.value ? plain(f.value) === plain(was.value) : line)) return false;
    return Object.assign(f, f.value ? {} : { value: was.value, side: line.side, box: line.box }, { status: "found", by_user: true });
  }).map(([key]) => key);
}

async function readFiles(event) {
  event.preventDefault();
  if (!state.files.length) return;
  problem("");
  try {
    const reading = await send(state.files), kept = state.before ? remember(reading, state.reading) : [];
    await take(reading, false);
    if (kept.length) $("#notes").prepend(el("p", { className: "note", role: "status", textContent: `We kept ${many(kept.length, "answer", "answers")} from last time, because the new label says the same: ${kept.map((k) => state.about.fields[k]).join("\u00a0· ")}.` }));
  } catch (e) { stage.still(); show("pack"); $("#pack-title").focus(); problem(sending.signal.aborted ? "" : e.message); }
}

// One more photo of the same pack is read alone. It fills in what was not read well before, and the user's own answers stay.
async function addPhotos(files) {
  $("#files").value = "";
  if (!files.length) return;
  const { reading } = state, from = reading.sides.length, filled = [];
  try {
    const more = await send(files);
    if (from + more.sides.length > 8) throw new Error(`One pack can have up to 8 sides, and this one has ${from} already.`);
    for (const [key, f] of Object.entries(more.fields)) {
      const was = reading.fields[key];
      if (f.side != null) f.side += from;
      if (key === "claims" && was.value && f.value) Object.assign(was, { value: `${was.value}\n${f.value}`, status: was.status === f.status ? was.status : "unsure", by_user: false });
      else if (f.value && (!was.value || (was.status === "unsure" && (f.status === "found" || f.value.length > was.value.length)))) reading.fields[key] = f;
      else continue;
      filled.push(key);
    }
    reading.sides.push(...more.sides);
    const mine = state.results.filter((r) => state.mine.has(r.id) && r.fields.length && !r.fields.some((k) => filled.includes(k))).map((r) => r.id);
    await take(reading, false, [state.names, ...files.map((f) => f.name)].join(", "));
    state.mine = new Set(mine);
    draw();
    $("#notes").prepend(el("p", { className: "note", role: "status", textContent: filled.length ? `${files.length > 1 ? "The new photos" : "The new photo"} gave us ${many(filled.length, "detail", "details")}: ${filled.map((k) => state.about.fields[k]).join(", ")}.` : "We found nothing new there. Try closer, in daylight, with the text flat and straight." }));
  } catch (e) { stage.still(); show("result"); $("#verdict").focus(); if (!sending.signal.aborted) $("#notes").prepend(el("p", { className: "error", role: "alert", textContent: e.message })); }
}

async function openSample(key, button) {
  problem("");
  const note = $("small", button), was = note.textContent;
  const slow = setTimeout(() => { note.textContent = "Opening this label"; button.setAttribute("aria-busy", "true"); }, 400);
  $$("#samples button").forEach((b) => { b.disabled = true; });
  try {
    const sample = await api(`samples/${key}.json`);
    setPack(sample.pack);
    await take(sample.reading, sample.saved, sample.title, key !== DEMO || !laid);
  } catch (e) { problem(e.message); } finally { clearTimeout(slow); note.textContent = was; button.removeAttribute("aria-busy"); $$("#samples button").forEach((b) => { b.disabled = false; }); }
}

async function take(reading, saved, name, enter) {
  const pack = $("#pack"), page = reading.sides[0]?.size_mm;
  const height = $("[name=height]", pack), width = $("[name=width]", pack);
  const fromPdf = !!page && !height.value && !width.value;
  if (fromPdf) { height.value = page[1]; width.value = page[0]; showFor(pack); }
  const results = (await post("api/check", { pack: packFrom(pack), fields: reading.fields })).results;
  clearTimeout(tour);
  Object.assign(state, { reading, results, saved, sizeFromPdf: fromPdf || (reading === state.reading && state.sizeFromPdf), mine: new Set(), gone: [], names: name || state.files.map((f) => f.name).join(", ") });
  await stage.load(reading.sides, enter);
  $("#pack-here").append(pack);
  show("result");
  tab("list");
  drawFields();
  $("#result").classList.add("arrive");
  setTimeout(() => $("#result").classList.remove("arrive"), 2000);
  draw(true);
  stage.sweep();
  scrollTo(0, 0);
  $("#verdict").focus({ preventScroll: true });
}

function startAgain(corrected) {
  state.before = corrected ? state.results : null;
  state.files = [];
  $("#pack-place").append($("#pack"));
  if (!corrected) { setPack({}); state.mine = new Set(); state.reading = null; }
  $("#start-title").textContent = corrected ? "Check the corrected label" : "Check your label before you print it";
  $("#start-lead").textContent = corrected ? "Upload every side of the new artwork. See what is fixed, what is left, and anything new." : "Upload the artwork. See each mistake on the label, the rule behind it, and text you can copy.";
  $("#go").textContent = corrected ? "Check the corrected label" : "Check this label";
  $("#back").hidden = !corrected;
  $("#samples-box h2").textContent = corrected ? "Or open one of our samples" : "No label ready? Open one of ours";
  drawFiles(); scrollTo(0, 0); $("#files").focus({ preventScroll: true });
}

// A phone may reload the page when someone switches apps, so this tab keeps the label until it closes or a new label is started.
// shortcut: a browser keeps about 5 MB, so eight very detailed photos may not fit. Use IndexedDB if that turns out to matter.
function keepLabel() {
  const { reading, saved, names, sizeFromPdf, gone, mine } = state, before = $("#result").hidden ? null : state.before;
  if (!reading && !$("#back").hidden) return;             // Back left the last label on offer
  try {
    sessionStorage.removeItem("label");
    if (reading) sessionStorage.removeItem("files");
    else sessionStorage.setItem("pack", JSON.stringify(packFrom($("#pack"))));
    if (reading) sessionStorage.setItem("label", JSON.stringify({ reading, saved, names, pack: packFrom($("#pack")), printed: $("#printed").checked, sizeFromPdf, gone, mine: [...mine], before }));
    return !!reading;
  } catch { /* storage is off or full, so nothing is kept */ }
}

// Opening the camera for the next side can reload the page too, so chosen files wait here until they are read.
let keeping = 0;
async function keepFiles() {
  const turn = ++keeping, list = [];
  try {
    sessionStorage.removeItem("files");
    if (state.reading) return;                            // the last label needs the space
    for (const f of state.files) {
      const small = await lighter(f), text = new FileReader();
      await new Promise((done, failed) => { text.onload = done; text.onerror = failed; text.readAsDataURL(small); });
      list.push([f.name, text.result]);
    }
    if (turn === keeping && list.length && !state.reading) sessionStorage.setItem("files", JSON.stringify(list));
  } catch { /* storage is off or full, so nothing is kept */ }
}

function pickUpFiles() {
  try {
    const kept = JSON.parse(sessionStorage.getItem("files")), pack = JSON.parse(sessionStorage.getItem("pack"));
    if (!kept) return false;
    if (pack) { setPack(pack); showFor($("#pack")); }
    addFiles(kept.map(([name, url]) => { const [type, data] = url.slice(5).split(";base64,"); return new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], name, { type }); }));
    return true;
  } catch { return false; }
}

async function pickUp() {
  try {
    const kept = JSON.parse(sessionStorage.getItem("label"));
    if (!kept) return false;
    setPack(kept.pack);
    state.before = kept.before;
    await take(kept.reading, kept.saved, kept.names, false);
    Object.assign(state, { sizeFromPdf: kept.sizeFromPdf, gone: kept.gone, mine: new Set(kept.mine) });
    $("#printed").checked = kept.printed;
    draw();
    return true;
  } catch { setPack({}); state.before = null; return false; }
}

// ---------- the inspection table ----------

function marks({ fields, results }) {
  return Object.entries(fields).filter(([, f]) => f.box).map(([key, f]) => {
    const about = results.filter((r) => r.n && r.fields.includes(key));
    return about.length && { key, side: f.side, box: f.box, tone: about[0].status, numbers: about.map((r) => r.n).join(", "), label: about.map((r) => `${r.n}. ${r.title}`).join(", ") };
  }).filter(Boolean);
}

// Put the label of the last result back on the table.
async function lay(enter) {
  await stage.load(state.reading.sides, enter);
  draw();
}

// The first screen shows the checker at work on a made-up label, then one of its mistakes up close, once.
let tour = 0;
async function demo() {
  const slow = setTimeout(() => {
    if ($("#page-check").dataset.step !== "files" || laid) return;
    $("#caption").replaceChildren(el("div", {}, el("strong", { textContent: "Loading an example label" })));
    $("#caption").hidden = false;
  }, 400);
  try {
    const { reading, pack } = await api(`samples/${DEMO}.json`), [width, height] = reading.sides[0].size_mm;
    const { results } = await post("api/check", { pack: { width, height, ...pack }, fields: reading.fields });
    if ($("#page-check").dataset.step !== "files" || state.before) return;
    number(results);
    await stage.load(reading.sides, true);
    laid = { fields: reading.fields, results };
    const all = marks(laid), first = all.find((m) => m.tone === "fix");
    stage.mark(all, true);
    stage.sweep();
    caption();
    if (calm.matches || !first) return;
    tour = setTimeout(() => { stage.focus(first.key); tour = setTimeout(() => stage.focus(null), 2600); }, 1500);
  } catch { caption(); /* the page works without the example */ } finally { clearTimeout(slow); }
}
for (const type of ["pointerdown", "keydown"]) addEventListener(type, () => clearTimeout(tour));

let current = null;    // the result the table is showing up close
function caption(key) {
  const about = key ? laid.results.filter((r) => r.n && r.fields.includes(key)) : [];
  current = about.find((r) => r.id === current?.id) || about[0] || null;
  const box = $("#caption"), example = !!laid && $("#result").hidden && !state.before;
  box.hidden = !current && !example;
  if (current) box.replaceChildren(el("span", { className: `num ${current.status}`, textContent: current.n }), el("div", {}, el("strong", { textContent: current.title }), el("p", { textContent: current.message })));
  else if (example) box.replaceChildren(el("div", {}, el("strong", { textContent: "A made-up label with planted mistakes" }), el("p", { textContent: "Pick a number to look closer." })));
  $$(".item").forEach((n) => {
    const here = !!current && n.id === `r-${current.id}`, button = $("[data-act=look]", n);
    here ? n.setAttribute("aria-current", "true") : n.removeAttribute("aria-current");
    if (button) button.textContent = here ? "Show the whole label" : "Show on the label";
  });
}
stage.onfocus = caption;
stage.onpick = (key) => {
  if ($("#result").hidden) return stage.focus(key);
  current = null;
  tab("list");
  stage.focus(key);
  if (current) $(`#r-${current.id}`)?.scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
};

function look(r) {
  const same = current?.id === r.id;
  current = r;
  stage.focus(same ? null : r.fields.find((k) => state.reading.fields[k]?.box && $(`.spot[data-key="${k}"]`)));
}

// ---------- results ----------

const status = (r) => (r.status === "check" && state.mine.has(r.id) ? "mine" : r.status);
const pick = (...kinds) => state.results.filter((r) => kinds.includes(status(r)));

// The detail this card is asking about. The rules name it in the message.
const question = (r) => (status(r) === "check" ? r.fields.find((k) => state.reading.fields[k]?.status === "unsure" && r.message.includes(`“${state.about.fields[k]}”`)) : null);

// The text it can offer to confirm. A heading on its own is not an answer.
const heard = (r) => (question(r) && !r.message.includes("could not") ? state.reading.fields[question(r)].value : "");
const unheard = () => pick("check").filter((r) => question(r) && !heard(r)).map(question);

function answer(key, value, status_, spot) {
  Object.assign(state.reading.fields[key], spot, { value, status: status_, by_user: true });
  if (status_ === "missing") Object.assign(state.reading.fields[key], { box: null, side: null, height_mm: null, clear: null });
  state.results.filter((r) => r.fields.includes(key)).forEach((r) => state.mine.delete(r.id));   // what the user confirmed has changed
}

// An answer given on a result card. The next question moves to where this one was.
function reply(r, value, status_, glide) {
  const card = $(`#r-${r.id}`), top = Math.max(card.getBoundingClientRect().top, parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop)), ids = $$(".item").map((n) => n.id), zoomed = current?.id === r.id;
  answer(question(r), value, status_);
  drawFields();
  check(() => {
    let next;
    if (zoomed) stage.focus(null);
    settle(() => {
      draw();
      next = ids.slice(ids.indexOf(card.id)).map((id) => $(`#${id} [data-act=reply]`)).find(Boolean)?.closest(".item");
      if (next) scrollBy(0, next.getBoundingClientRect().top - top);
    }, glide);
    if (zoomed && next) $("[data-act=look]", next)?.click();
    (next ? $("[data-act=reply]", next) : $("#verdict")).focus({ preventScroll: true });
  });
}

let running = 0;
async function check(show_ = draw) {
  const turn = ++running;
  try {
    const { results } = await post("api/check", { pack: packFrom($("#pack")), fields: state.reading.fields });
    if (turn !== running) return;               // a newer edit is already being checked
    state.results = results;
    show_();
  } catch (e) {
    if (turn !== running) return;
    $("#notes .stale")?.remove();              // drawing the results again clears it too
    $("#notes").prepend(el("div", { className: "error stale", role: "alert" }, `We kept your change, but these results are out of date. ${e.message}`,
      el("button", { type: "button", className: "small", textContent: "Try again", onclick: () => check(show_) })));
  }
}

function number(results) {
  let n = 0;
  results.forEach((r) => { r.n = ["fix", "check", "later"].includes(status(r)) ? ++n : null; });
}

function draw(fresh) {
  number(state.results);
  laid = { fields: state.reading.fields, results: state.results };
  drawVerdict(); drawNotes(); drawChanges(); drawGroups();
  stage.mark(marks(laid), fresh);
  if (!current) caption();
}

const TABS = ["list", "read", "pack"];
function tab(name) {
  if ($(`#pane-${name}`).hidden) stage.focus(null);
  $("#tabs").dataset.at = TABS.indexOf(name);
  for (const t of TABS) {
    $(`#pane-${t}`).hidden = t !== name;
    $(`#tab-${t}`).setAttribute("aria-selected", String(t === name));
    $(`#tab-${t}`).tabIndex = t === name ? 0 : -1;
  }
}

// Cards that stay slide to their new place, so the list does not jump when one leaves.
// The next question lands where the last one was, so the second click of a double-click would answer it unread.
let landed = 0, last = { clientX: -99, clientY: 0 };
$("#result").addEventListener("click", (e) => {
  const same = Math.hypot(e.clientX - last.clientX, e.clientY - last.clientY) < 16;     // a quick click elsewhere is meant
  if (same && performance.now() - landed < 500 && e.target.closest(".item button, .field button")) { e.preventDefault(); e.stopPropagation(); }
  last = e;
}, true);
$("#result").addEventListener("keydown", (e) => { if (e.repeat && e.key === "Enter" && e.target.closest(".item button, .field button")) e.preventDefault(); });      // nor may a held key

function settle(change, glide) {
  const was = new Map($$(".item").map((n) => [n.id, n.getBoundingClientRect().top]));
  change();
  if (glide && !calm.matches) for (const n of $$(".item")) {
    const by = was.get(n.id) - n.getBoundingClientRect().top;
    if (by) n.animate([{ transform: `translateY(${by}px)` }, { transform: "none" }], { duration: 240, easing: EASE_OUT });
  }
  landed = performance.now();
}

function drawVerdict() {
  const fix = pick("fix").length, ask = pick("check").length, ok = pick("ok").length, later = pick("later").length, mine = pick("mine").length;
  const blind = state.reading.sides.every((s) => !s.readable) && !fix && !ok;
  $("#verdict").textContent = blind ? "We could not read this label"
    : fix ? `${many(fix, "thing", "things")} to fix${$("#printed").checked ? "" : " before you print"}`
    : ask ? `${many(ask, "thing needs", "things need")} your check`
    : `No problems found in the ${many(ok, "check", "checks")} we ran`;
  $("#verdict-note").hidden = !blind;
  $("#verdict-note").textContent = blind ? "Take the photo again in daylight, flat and straight, with one side in each photo. A PDF from your designer works best." : "";
  const open = blind ? [] : asked();
  $$(".field").forEach((n) => n.classList.toggle("asked", open.includes(n)));
  $("#confirm").hidden = !open.length;
  $("#confirm").textContent = `Confirm ${many(open.length, "detail", "details")}`;
  $("#recheck").classList.toggle("main", !open.length);
  $("#tab-read").textContent = open.length ? `What we read (${open.length})` : "What we read";
  $("#recheck").textContent = blind ? "Upload a clearer photo" : fix || ask ? "Check the corrected label" : "Check a new version";
  const counts = [["fix", fix, "to fix"], ["check", ask, "to check"], ["later", later, "print later"], ["na", mine, "checked by you"], ["ok", ok, "no\u00a0problem"]].filter(([, n]) => n);
  $("#strip").hidden = blind;
  $("#strip").setAttribute("aria-label", counts.map(([, n, words]) => `${n} ${words}`).join(", "));
  $("#strip").replaceChildren(...counts.map(([tone, n, words]) => { const part = el("div", { className: tone }, el("b", { textContent: n }), el("span", { textContent: words })); part.style.flexGrow = n; return part; }));
}

function drawNotes() {
  const { reading, saved } = state, notes = [];
  if (saved) notes.push("This is a made-up label, and its reading was saved earlier. Your own files are read live.");
  else if (!reading.ai) notes.push("We read this without AI, by looking for common label words, so it asks you more.");
  const dim = reading.sides.map((s, n) => (s.readable ? 0 : n + 1)).filter(Boolean);
  if (dim.length && dim.length < reading.sides.length) notes.push(`${dim.length > 1 ? "Sides" : "Side"} ${dim.join(" and ")} ${dim.length > 1 ? "were" : "was"} hard to read, so please check details that come from there.`);
  if (state.sizeFromPdf) notes.push("We took the pack size from your PDF page. If the page is bigger than one side of the pack, correct it under “About the pack”.");
  const photo = reading.sides.some((s) => !s.live), lost = asked().map((n) => n.dataset.key).filter((k) => !reading.fields[k].value || unheard().includes(k)), more = !saved && lost.length > 0 && reading.sides.length < 8 && $("#verdict-note").hidden;
  const gone = state.gone.filter(([k]) => reading.fields[k].by_user && reading.fields[k].status === "missing"), it = lost.length === 1;
  const all = (keys, change) => { keys.forEach(change); drawFields(); check().then(() => { $("#verdict").focus(); $("#verdict").scrollIntoView(); }); };
  $("#notes").replaceChildren(...notes.map((textContent) => el("p", { className: "note", textContent })), more && el("div", { className: "add-photo" },
    el("p", { textContent: `We did not find ${many(lost.length, "detail", "details")}. If ${it ? "it is" : "they are"} on ${photo ? "the pack, add a closer photo of that part" : "a side you have not uploaded, add it"}. Your answers so far stay.` }),
    el("p", { className: "hint", textContent: lost.map((k) => state.about.fields[k]).join("\u00a0· ") }),
    el("div", { className: "actions" }, el("button", { type: "button", textContent: photo ? "Add a photo" : "Add a side", onclick: () => $("#files").click() }),
      !it && el("button", { type: "button", className: "ghost", id: "none", textContent: "None of them is on the pack", onclick: () => { state.gone = lost.map((k) => [k, { ...reading.fields[k] }]); all(lost, (k) => answer(k, "", "missing")); } }))) || "",
  gone.length > 0 && el("div", { className: "add-photo" }, el("p", { textContent: `You said ${many(gone.length, "detail is", "details are")} not on the pack.` }),
    el("button", { type: "button", id: "undo-none", textContent: "Undo", onclick: () => { state.gone = []; all(gone, ([k, was]) => Object.assign(reading.fields[k], was)); } })) || "");
}

function drawChanges() {
  $("#changes").hidden = !state.before;
  if (!state.before) return;
  const old = Object.fromEntries(state.before.map((r) => [r.id, r.status])), checks = pick("check");
  const list = (test) => state.results.filter((r) => test(old[r.id], r.status));
  const part = (title, tone, items, none) => el("div", { className: items.length ? tone : "na" }, el("h2", { textContent: `${title}: ${items.length}` }),
    items.length ? el("ul", {}, items.map((r) => el("li", {}, icon(tone), r.title))) : el("p", { className: "hint", textContent: none }));
  $("#changes").replaceChildren(
    part("Fixed", "ok", list((was, now) => was === "fix" && now !== "fix" && now !== "check"), "Nothing yet."),
    part("Still to fix", "fix", list((was, now) => was === "fix" && now === "fix"), "Nothing left from last time."),
    part("New problems", "fix", list((was, now) => was !== "fix" && now === "fix"), "No new problems."),
    checks.length ? part("Please check", "check", checks) : "");
}

function drawGroups() {
  const opened = new Set($$("#groups details[open]").map((d) => d.dataset.key));
  const fold = (key, title, kind, items, body) => items.length && el("details", { className: `bunch ${kind}`, "data-key": key, open: opened.has(key) },
    el("summary", {}, icon(kind), `${title} (${items.length})`), body(items));
  const bunch = (title, kind, items) => items.length && el("div", { className: `bunch ${kind}` }, el("h2", {}, icon(kind), `${title} (${items.length})`), items.map(item));
  const typed = (r) => status(r) === "ok" && r.fields.some((k) => state.reading.fields[k]?.by_user);
  const lines = (items) => el("ul", { className: "lines" }, items.map((r) => el("li", {}, r.title, el("small", { textContent: r.message + (typed(r) ? " This uses text you confirmed or typed." : "") }), hindi(r), rule(r),
    status(r) === "mine" && el("button", { type: "button", className: "ghost small", textContent: "Undo", onclick: () => { state.mine.delete(r.id); draw(); } }))));
  $("#fix-list").replaceChildren(pick("fix", "check").length ? copyButton(fixList(), "Copy fix list") : "");
  $("#groups").replaceChildren(...[
    bunch("Fix first", "fix", pick("fix").filter((r) => r.weight === 1)), bunch(pick("fix").some((r) => r.weight === 1) ? "Then fix" : "Fix", "fix", pick("fix").filter((r) => r.weight > 1)),
    bunch("Please check", "check", pick("check")), bunch("Print later", "later", pick("later")),
    fold("mine", "You checked these yourself", "na", pick("mine"), lines), fold("ok", "No problems found", "ok", pick("ok"), lines), fold("na", "Does not apply", "na", pick("na"), lines),
  ].filter(Boolean));
}

// The whole list as one message, to send to whoever edits the artwork.
const fixList = () => [`${state.names}: ${$("#verdict").textContent}`, ...pick("fix", "check").map((r) => `${r.n}. ${r.title}\n${r.message}${heard(r) ? `\nWe read: “${heard(r)}”` : ""}${useful(r) ? `\nUse this text: ${r.fix}` : ""}\n(${r.clause}, ${r.law})`)].join("\n\n");

const hindi = (r) => $("#hindi").getAttribute("aria-pressed") === "true" && el("p", { className: "hi", lang: "hi", textContent: r.hi });
const rule = (r) => el("p", { className: "rule" }, el("a", { href: r.url, target: "_blank", rel: "noopener", textContent: r.clause }), `, ${r.law}`);

// An unsure reading may be correct already, so new text is only offered when something is missing or wrong.
const useful = (r) => r.fix && (status(r) !== "check" || (question(r) ? !heard(r) : r.fields.every((k) => !state.reading.fields[k]?.value)));

// What can be stamped at packing, and the box it ticks in the pack details
const STAMPED = { batch: "batch", mfg_date: "dates", mrp: "mrp", unit_price: "mrp" };

function item(r) {
  const asks = question(r), read = heard(r);
  const seen = r.fields.some((k) => state.reading.fields[k]?.box);
  const card = el("article", { className: `item ${r.status}`, id: `r-${r.id}` },
    el("h3", { textContent: r.title }), el("span", { className: "num", textContent: r.n, "aria-label": `Number ${r.n}` }),
    el("p", { textContent: r.message }), hindi(r), read && el("p", { className: "said", textContent: `We read: “${read}”` }),
    useful(r) && el("div", { className: "use" }, el("pre", { textContent: r.fix }), copyButton(r.fix)),
    el("div", { className: "actions" },
      asks && el("button", { type: "button", className: "small", "data-act": "reply", textContent: read ? "This is right" : "Not on the label", onclick: (e) => reply(r, read, read ? "found" : "missing", e.detail > 0) }),
      asks && el("button", { type: "button", className: "small", textContent: read ? "Correct it" : asks === "veg_mark" ? "Choose it" : "Type it", onclick: () => visit($(`.field[data-key=${asks}]`), "textarea, select") }),
      seen && el("button", { type: "button", className: "small", "data-act": "look", textContent: current?.id === r.id ? "Show the whole label" : "Show on the label", onclick: () => look(r) }),
      ...[["Enter the pack height", "Enter the pack size", "height"], ["Your ingredients include a sulphite", "Answer about sulphites", "sulphite"]].map(([start, textContent, name]) =>
        r.message.startsWith(start) && el("button", { type: "button", className: "small", textContent, onclick: () => { tab("pack"); $(`#pack [name=${name}]`).focus(); } })),
      STAMPED[r.fields[0]] && /missing from the label|no real value|could not (find|read what)/.test(r.message) && el("button", { type: "button", className: "small", textContent: "We stamp this at packing", onclick: () => { $(`#pack [name=later][value=${STAMPED[r.fields[0]]}]`).click(); $("#verdict").focus({ preventScroll: true }); } }),
      r.status === "check" && el("button", { type: "button", className: `small${asks ? " ghost" : ""}`, "data-act": "mine", textContent: "I checked this", onclick: (e) => {
        const all = $$("[data-act=mine]"), next = all[all.indexOf(e.currentTarget) + 1]?.closest(".item").id;
        if (current?.id === r.id) stage.focus(null);
        settle(() => { state.mine.add(r.id); draw(); }, e.detail > 0);
        ($(`#${next} [data-act=mine]`) || $("#verdict")).focus({ preventScroll: true });
      } }),
      !asks && !r.message.startsWith("Enter the pack height") && r.fields.length > 0 && r.status !== "later" && el("button", { type: "button", className: "small", textContent: "Correct what we read", onclick: () => { tab("read"); $(`#f-${r.fields.find((k) => state.reading.fields[k]?.status !== "found") || r.fields[0]}`).focus(); } })),
    $("#printed").checked && r.sticker && el("p", { className: "advice", textContent: r.sticker }),
    rule(r));
  if (current?.id === r.id) card.setAttribute("aria-current", "true");
  return card;
}

// ---------- what we read ----------

// The details that an open check is waiting for. The others change nothing, so nobody has to answer them.
const asked = () => $$(".field").filter((n) => state.reading.fields[n.dataset.key].status === "unsure" && pick("check").some((r) => r.fields.includes(n.dataset.key)));

function askNext(after) {
  const all = asked(), next = all.find((n) => after && after.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING) || all[0];
  if (!next) { tab("list"); scrollTo(0, 0); return $("#verdict").focus({ preventScroll: true }); }
  visit(next, "[data-act=yes]:not([hidden])");
  if (after) landed = performance.now();
}

function visit(node, first) {
  tab("read");
  if ($(".pick", node)) $(".pick", node).open = true;
  ($(first, node) || $("textarea, select", node)).focus({ preventScroll: true });
  node.scrollIntoView({ block: "center", behavior: calm.matches ? "auto" : "smooth" });
}

function drawFields() {
  const food = ["ingredients", "allergens", "nutrition", "licence", "best_before", "claims", "batch"], isFood = $("#pack [name=category]").value === "food";
  $("#fields").replaceChildren(...Object.entries(state.about.fields).filter(([k]) => isFood || !food.includes(k)).map(([key, title]) => field(key, title)));
}

// Lines we read on the label, to pick instead of typing. The name is usually among the largest letters.
function picker(key, use) {
  const known = Object.values(state.reading.fields).map((f) => f.value).join("\n"), tall = ({ box }) => box[3] - box[1];
  const lines = state.reading.sides.flatMap((s, side) => s.lines.map((l) => ({ ...l, side }))).filter((l) => !known.includes(l.text));
  if (key === "name") lines.sort((a, b) => tall(b) - tall(a));
  return lines.length > 0 && el("details", { className: "pick" }, el("summary", { textContent: "Pick it from the label's text" }), el("ul", {}, lines.map((l) => el("li", {},
    el("button", { type: "button", className: "small", textContent: l.text, onmousedown: (e) => e.preventDefault(), onclick: () => use(l) })))));     // the text box keeps focus, so what was typed so far is not saved yet
}

function field(key, title) {
  const f = state.reading.fields[key], id = `f-${key}`, bare = !!f.value && unheard().includes(key);
  const [tone, words] = f.by_user ? ["ok", f.status === "missing" ? "You said it is not on the label" : "Confirmed by you"]
    : f.status === "found" ? ["ok", "Read clearly"] : f.status === "missing" ? ["fix", "Not found on the label"] : ["check", bare ? "We only read the heading" : f.value ? "Please confirm this" : "We did not find this"];
  let spot = {};         // where the picked lines are on the label
  const set = (value, state_) => {
    const last = document.activeElement?.dataset?.act, waiting = asked().includes(card);
    answer(key, value, state_, spot);
    const fresh = field(key, title);
    card.replaceWith(fresh);
    if (last) ($(`[data-act=${last}]`, fresh) || $(`#${id}`)).focus();
    check().then(() => {       // go on to the next question, unless the user has already gone somewhere else
      const at = document.activeElement;
      if (waiting && (fresh.contains(at) || !at.closest("a, button, input, select, textarea"))) askNext(fresh);
    });
  };
  const input = key === "veg_mark"
    ? el("select", { id, onchange: (e) => e.target.value && set(e.target.value === "none" ? "" : e.target.value, e.target.value === "none" ? "missing" : "found") },
      [["", "Not sure"], ["green", "Green circle: vegetarian"], ["brown", "Brown triangle: non-vegetarian"], ["none", "No mark on the label"]].map(([value, textContent]) => el("option", { value, textContent })))
    : el("textarea", { id, value: f.value, rows: Math.min(8, Math.max(1, f.value.split("\n").length, Math.ceil(f.value.length / 42))), maxLength: 6000, oninput: () => typed(), onchange: (e) => (e.target.value.trim() ? set(e.target.value.trim(), "found") : set("", "missing")) });
  if (key === "veg_mark") input.value = f.status === "missing" ? "none" : f.value;
  const yes = el("button", { type: "button", className: "small", "data-act": "yes", hidden: !f.value || bare, textContent: "This is right", onclick: () => set(input.value.trim(), "found") });
  const no = el("button", { type: "button", className: "ghost small", "data-act": "no", textContent: "Not on the label", onclick: () => set("", "missing") });
  // With nothing found there is one answer to give at a time, so the buttons swap and the lines below stay where they are.
  const typed = () => { yes.hidden = !input.value.trim(); if (!f.value) no.hidden = !yes.hidden; if (yes.hidden) spot = {}; };
  const use = ({ text, side, box: [x0, y0, x1, y1] }) => {
    const b = spot.side === side ? spot.box : [1, 1, 0, 0];
    spot = { side, box: [Math.min(b[0], x0), Math.min(b[1], y0), Math.max(b[2], x1), Math.max(b[3], y1)] };
    input.value = `${input.value.trim()} ${text}`.trim();
    typed();
    stage.aim(spot);
  };
  const card = el("div", { className: "field", "data-key": key, onfocusin: () => stage.aim(f.box && { side: f.side, box: f.box }) }, el("label", { htmlFor: id, textContent: title }), input,
    el("div", { className: `state ${tone}` }, icon(tone), el("span", { textContent: words }),
      f.status === "unsure" && yes,
      key !== "veg_mark" && !(f.by_user && f.status === "missing") && no),
    f.status === "unsure" && (!f.value || bare) && key !== "veg_mark" && picker(key, use));
  return card;
}

// ---------- report ----------

addEventListener("beforeprint", () => {
  if ($("#result").hidden || !state.reading || $("#report-pages").firstChild) return;        // some browsers say this twice
  $("#tabs").dataset.was = TABS[$("#tabs").dataset.at];
  tab("list");
  $$("#groups details").forEach((d) => { d.dataset.was = d.open; d.open = true; });
  const paper = marks(laid), { height, width, depth } = packFrom($("#pack")), chosen = (name) => $(`#pack [name=${name}]`).selectedOptions[0].textContent;
  const size = height && width ? `${height} mm high, ${width} mm wide${depth ? `, ${depth} mm deep` : ""}` : "size not given, so the smallest letter height was not checked";
  $("#report-pages").replaceChildren(
    el("p", { textContent: `PackSahi report for ${state.names}. Checked on ${new Date().toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}.` }),
    el("p", { textContent: `Pack: ${chosen("category")}, ${chosen("shape").toLowerCase()}, ${size}.` }),
    ...state.reading.sides.map((s, n) => el("div", { className: "sheet" }, el("img", { src: s.image, alt: `Side ${n + 1}` }), paper.filter((m) => m.side === n).map((m) => {
      const spot = el("div", { className: `spot ${m.tone}` }, el("span", { className: "pin", textContent: m.numbers }));
      place(spot, m.box);
      return spot;
    }))));
});
addEventListener("afterprint", () => {
  if (!$("#report-pages").firstChild) return;
  $("#report-pages").replaceChildren();
  $$("#groups details").forEach((d) => { d.open = d.dataset.was === "true"; });
  tab($("#tabs").dataset.was);
});

// ---------- label text builder ----------

function setUpBuilder() {
  const copy = $("#pack").cloneNode(true);
  copy.removeAttribute("id");
  $$("[name=all_sides], [name=qr], [name=sulphite]", copy).forEach((n) => n.closest("label").remove());
  $("[role=group]", copy).remove();
  $(".size-hint", copy).textContent = "The pack's size decides how tall the letters must be.";
  $("#builder-pack").append(copy);
  $("#nutrients").append(...state.about.nutrients.map((k) => el("label", {}, k, el("input", { type: "number", min: 0, step: "any", inputMode: "decimal", "data-nutrient": k }))));
  const form = $("#builder"), refresh = () => showFor(form), parts = $$("input, select, textarea", form);
  // A phone may reload the page while someone looks up their licence number, so what they typed is kept until the tab closes.
  const keep = () => { try { sessionStorage.setItem("builder", JSON.stringify(parts.map((n) => (n.type === "checkbox" ? n.checked : n.value)))); } catch { /* storage is off, so nothing is kept */ } };
  try { JSON.parse(sessionStorage.getItem("builder"))?.forEach((v, i) => { parts[i][typeof v === "boolean" ? "checked" : "value"] = v; }); } catch { /* start empty */ }
  let wait = 0;
  form.addEventListener("reset", (e) => { if (confirm("Clear everything you typed?")) setTimeout(() => { refresh(); keep(); write(); }); else e.preventDefault(); });
  $("#to-sheet").addEventListener("click", () => { $("#written").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth" }); $("#written").focus({ preventScroll: true }); });
  for (const type of ["input", "change"]) form.addEventListener(type, () => { refresh(); keep(); clearTimeout(wait); wait = setTimeout(write, 300); });
  form.addEventListener("submit", (e) => e.preventDefault());
  refresh();
  write();
}

let writing = 0;
const written = {};    // the text of each line last time, so the sheet can show what just changed
async function write() {
  const form = $("#builder"), value = (n) => $(`[name=${n}]`, form).value, number = (n) => (value(n) ? Number(value(n)) : null), turn = ++writing;
  const nutrition = Object.fromEntries($$("[data-nutrient]", form).filter((n) => n.value).map((n) => [n.dataset.nutrient, Number(n.value)]));
  const error = $("#builder-error");
  try {
    const { lines, warnings } = await post("api/build", { pack: packFrom(form), name: value("name"), quantity: value("quantity"), mrp: value("mrp"), maker: value("maker"), care: value("care"),
      licence: value("licence"), country: value("country"), ingredients: value("ingredients"), nutrition, serving: number("serving") });
    if (turn !== writing) return;
    error.hidden = true;
    for (const box of $$("input:not([type]), textarea", form)) {
      const label = box.closest("label"), wrong = warnings.filter((w) => w.field === box.name).map((w) => w.message).join(" ");
      let note = $(".wrong", label);
      if (!wrong) note?.remove();
      else if (note || box !== document.activeElement) {              // not while the first "100" of "100 g" is being typed
        if (!note) label.append(note = el("small", { className: "wrong" }));
        note.textContent = wrong;
      }
      box.setAttribute("aria-invalid", String(!!$(".wrong", label)));
    }
    $("#to-sheet").textContent = `See your label text${warnings.length ? ` (${warnings.length} to correct)` : ""}`;
    const first = !Object.keys(written).length;
    $("#written").replaceChildren(
      el("div", { className: "bar" }, el("p", { textContent: "Your label text" }), copyButton(lines.map((l) => l.text).join("\n\n"), "Copy all")),
      warnings.length ? el("div", { className: "warn" }, el("h2", {}, icon("fix"), `Correct these first (${warnings.length})`), warnings.map((w) => el("p", {}, el("strong", { textContent: `${w.title}. ` }), w.message))) : "",
      el("div", { className: "paper" }, lines.map((l) => el("article", { className: !first && written[l.key] !== l.text ? "line changed" : "line" }, el("h2", { textContent: l.title }),
        l.text.includes(" | ") ? grid(l.text) : el("p", { className: "text" }, blanks(l.text)), copyButton(l.text), l.min_mm && el("p", { className: "hint", textContent: `Letters at least ${l.min_mm} mm tall` })))));
    lines.forEach((l) => { written[l.key] = l.text; });
  } catch (e) { if (turn === writing) { error.textContent = `This text is out of date. ${e.message}`; error.hidden = false; } }
}
const blanks = (text) => text.split(/(\[[^\]]+\])/).map((part) => (part.startsWith("[") ? el("mark", { textContent: part.slice(1, -1) }) : part));
const grid = (text) => el("table", {}, el("tbody", {}, text.split("\n").map((row) => el("tr", {}, row.split(" | ").map((cell) => el("td", {}, blanks(cell)))))));

// ---------- how we check ----------

function drawHow() {
  const { rules, accuracy, ai } = state.about;
  $("#rules tbody").replaceChildren(...rules.map((r) => el("tr", {}, el("td", {}, r.title, hindi(r)), el("td", {}, el("a", { href: r.url, target: "_blank", rel: "noopener", textContent: r.clause })))));
  $("#queue").replaceChildren(...rules.map((r) => el("li", { textContent: r.title })));
  const names = { keywords: "Reading without AI", perfect: "Rules on their own, given correct text", ai: "Reading with AI" };
  const heads = ["Mistakes planted", "Named as a mistake", "Asked you to check", "Missed", "False alarms"];
  const rows = Object.entries(accuracy).filter(([k]) => names[k]).flatMap(([k, groups]) => Object.entries(groups).map(([g, s]) => el("tr", {},
    el("td", { textContent: `${names[k]}, ${g === "unseen" ? "first run on a label kept apart until the end" : "on labels used while building"}` }), ...[s.planted, s.fix, s.check, s.missed, `${s.false_fix} on ${many(s.clean_labels, "label", "labels")}`].map((v, n) => el("td", { "data-head": heads[n], textContent: v })))));
  $("#accuracy").replaceChildren(
    el("p", { textContent: "We drew made-up labels, planted one known mistake at a time, and counted what the checker said." }),
    rows.length ? el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, ["Test", ...heads].map((textContent) => el("th", { scope: "col", textContent })))), el("tbody", {}, rows))) : el("p", { textContent: "No results saved yet." }),
    rows.length ? el("p", { className: "hint", textContent: "The false alarm on the kept-apart label was a phone number printed in a way we did not expect. We fixed that after the count." }) : "",
    accuracy.real_photos ? el("p", { textContent: accuracy.real_photos }) : "");
  const note = ai ? "Files go to our server, and the label text or photo goes to an AI service through OpenRouter to be read. We ask for providers that do not keep it. We do not store your files."
    : "Files are read on our server and are not stored. This copy is running without an AI service, so nothing is sent anywhere else.";
  $("#files-note").textContent = `${note} Your browser keeps the label you are working on in this tab, until you close the tab or start a new label.`;
  $("#privacy").textContent = note;
}

// ---------- start ----------

function route() {
  const page = ["write", "how"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "check";
  ["check", "write", "how"].forEach((p) => { $(`#page-${p}`).hidden = p !== page; });
  $$("nav a").forEach((a) => (a.hash === `#${page}` ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  scrollTo(0, 0);
}

let draft = 0;         // the notice that the Hindi is a draft leaves after a while, and the word stays on the button
async function begin() {
  const bench = $("#page-check"), open = () => ["files", "pack"].includes(bench.dataset.step) && !bench.hidden;
  $("#files").addEventListener("change", (e) => ($("#result").hidden ? addFiles : addPhotos)([...e.target.files]));
  $("#more").addEventListener("click", () => $("#files").click());
  addEventListener("dragover", (e) => { e.preventDefault(); bench.classList.toggle("over", open()); });
  addEventListener("dragleave", (e) => { if (!e.relatedTarget) bench.classList.remove("over"); });
  addEventListener("drop", (e) => { e.preventDefault(); bench.classList.remove("over"); if (open()) addFiles(e.dataTransfer.files); });
  $("#start").addEventListener("submit", readFiles);
  // While typing and not on leaving the box: a line that appears then would move the button someone is about to press.
  $("#pack").addEventListener("input", () => showFor($("#pack")));
  $("#pack").addEventListener("change", (e) => { if (!$("#result").hidden) { if (["height", "width"].includes(e.target.name)) state.sizeFromPdf = false; if (e.target.name === "category") drawFields(); check(); } });
  $("#confirm").addEventListener("click", () => askNext());
  $("#recheck").addEventListener("click", () => startAgain(true));
  $("#new").addEventListener("click", () => startAgain(false));
  $("#cancel").addEventListener("click", () => { if (!state.reading) setPack({}); state.files = []; drawFiles(); $("#files").focus(); });
  $("#stop").addEventListener("click", () => sending.abort());
  $("#back").addEventListener("click", async () => { if (!state.reading) return (await pickUp()) || problem("We could not open the last result. Check your connection and try again."); state.before = null; $("#pack-here").append($("#pack")); show("result"); draw(); $("#verdict").focus(); });
  $("#tabs").addEventListener("click", (e) => e.target.id && e.target !== e.currentTarget && tab(e.target.id.slice(4)));
  $("#tabs").addEventListener("keydown", (e) => {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (by) { const name = TABS[(Number($("#tabs").dataset.at) + by + TABS.length) % TABS.length]; tab(name); $(`#tab-${name}`).focus(); }
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && current) stage.focus(null, false); });
  $("#print").addEventListener("click", () => print());
  addEventListener("pagehide", keepLabel);
  document.addEventListener("visibilitychange", keepLabel);
  $("#printed").addEventListener("change", () => draw());
  $("#hindi").addEventListener("click", (e) => { const b = e.currentTarget, on = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", String(on)); $("#hindi-note").hidden = !on; $("#hindi-note").classList.remove("read"); clearTimeout(draft); draft = setTimeout(() => $("#hindi-note").classList.add("read"), 7000); $(".draft", b).hidden = !on; drawHow(); if (!$("#result").hidden) drawGroups(); });
  matchMedia("(orientation: portrait)").addEventListener("change", () => { const at = document.activeElement; if (at.matches("input, textarea, select")) at.scrollIntoView({ block: "center" }); });        // turning the phone while typing
  history.scrollRestoration = "manual";
  addEventListener("popstate", goBack);
  addEventListener("hashchange", () => { route(); $("#main").focus({ preventScroll: true }); });
  route();
  if ($("#files").files.length) addFiles([...$("#files").files]);        // chosen before this script had loaded
  try {
    const [about, samples] = await Promise.all([api("api/about"), api("samples/index.json")]);
    state.about = about;
    drawHow(); setUpBuilder(); showFor($("#pack"));
    if (!state.files.length) pickUp().then((found) => found || state.files.length || pickUpFiles() || demo());
    $("#samples").replaceChildren(...samples.map((s) => el("li", {}, el("button", { type: "button", onclick: (e) => openSample(s.key, e.currentTarget) }, el("img", { src: `samples/${s.key}-small.jpg`, alt: "" }), el("span", {}, el("strong", { textContent: s.title }), el("small", { textContent: s.note }))))));
  } catch (e) { problem(e.message); }
}
begin();
