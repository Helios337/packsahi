"use strict";
// The inspection table. Every side of the label lies on one surface, and a camera moves to a detail.
const $ = (q, root = document) => root.querySelector(q);
const $$ = (q, root = document) => [...root.querySelectorAll(q)];
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE_OUT = "cubic-bezier(0.23, 1, 0.32, 1)";

// A box on the label, a little larger than the text so its line does not touch the letters.
function place(el, [x0, y0, x1, y1]) {
  Object.assign(el.style, { left: `calc(${x0 * 100}% - 5px)`, top: `calc(${y0 * 100}% - 5px)`, width: `calc(${(x1 - x0) * 100}% + 10px)`, height: `calc(${(y1 - y0) * 100}% + 10px)` });
}

const stage = (() => {
  const root = $("#stage"), table = $("#table"), dim = $("#dim"), light = $("#light"), GAP = 28;
  let sheets = [], cam = { x: 0, y: 0, k: 1 }, active = null, sweeping = null, onpick = () => {}, onfocus = () => {}, turn = 0;

  const view = () => {
    const bar = $("#tools").offsetHeight + 24, side = Math.min(40, root.clientWidth * .07);
    return { w: root.clientWidth, h: root.clientHeight, left: side, top: 28, wide: root.clientWidth - 2 * side, high: root.clientHeight - 28 - bar };
  };

  // Try every number of columns and keep the one that shows the labels largest.
  function layout() {
    if (!sheets.length || !root.clientWidth) return;
    const v = view(), n = sheets.length;
    let best = null;
    for (let cols = 1; cols <= n; cols++) {
      const rows = Math.ceil(n / cols), w = (v.wide - GAP * (cols - 1)) / cols, h = (v.high - GAP * (rows - 1)) / rows;
      const sizes = sheets.map((s) => (w / s.ratio < h ? [w, w / s.ratio] : [h * s.ratio, h]));
      const area = sizes.reduce((sum, [a, b]) => sum + a * b, 0);
      if (!best || area > best.area) best = { area, cols, rows, sizes };
    }
    const rows = [];
    for (let i = 0; i < n; i += best.cols) rows.push(best.sizes.slice(i, i + best.cols).map((size, j) => ({ s: sheets[i + j], w: size[0], h: size[1] })));
    const tall = rows.map((r) => Math.max(...r.map((c) => c.h)));
    let y = v.top + (v.high - tall.reduce((a, b) => a + b, 0) - GAP * (rows.length - 1)) / 2;
    rows.forEach((row, i) => {
      let x = v.left + (v.wide - row.reduce((a, c) => a + c.w, 0) - GAP * (row.length - 1)) / 2;
      for (const { s, w, h } of row) {
        Object.assign(s, { x, y: y + (tall[i] - h) / 2, w, h });
        Object.assign(s.el.style, { left: `${s.x}px`, top: `${s.y}px`, width: `${w}px`, height: `${h}px` });
        x += w + GAP;
      }
      y += tall[i] + GAP;
    });
    spread();
  }

  // Lines that sit close together would hide each other's numbers. One in the way slides down a little if that is enough,
  // or else right, so the numbers of one printed line stay level with it and in order. The one being looked at keeps its place.
  function spread() {
    const set = [], rest = (s) => s.key !== active?.key, at = active && spotRect(active);
    for (const spot of sheets.flatMap((s) => s.spots).sort((a, b) => rest(a) - rest(b) || spotRect(a).x - spotRect(b).x || spotRect(a).y - spotRect(b).y)) {
      const pin = $(".pin", spot.el), r = spotRect(spot), w = pin.offsetWidth + 3, h = pin.offsetHeight + 3, left = r.x * cam.k - w, top = r.y * cam.k;
      let x = left, y = top, hit;
      while ((hit = set.find((o) => x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h))) {
        if (hit.y + hit.h - top <= h / 2 || hit.x + hit.w + w > root.clientWidth * cam.k) y = hit.y + hit.h;
        else x = hit.x + hit.w;
      }
      set.push({ x, y, w, h });
      pin.style.setProperty("--right", `${x - left}px`);
      pin.style.setProperty("--down", `${y - top}px`);
      // a number that would sit on the text being looked at leaves until the view moves on
      spot.el.classList.toggle("under", !!at && rest(spot) && x < (at.x + at.w) * cam.k && x + w > at.x * cam.k && y < (at.y + at.h) * cam.k && y + h > at.y * cam.k);
    }
  }

  function move(next, glide = true) {
    const closer = next.k !== cam.k;
    cam = next;
    table.classList.toggle("glide", glide && !calm.matches);
    table.style.transform = `translate(${cam.x}px, ${cam.y}px) scale(${cam.k})`;
    table.style.setProperty("--k", cam.k);
    root.classList.toggle("close", cam.k > 1.01);
    if (closer) spread();
  }

  // Centre a rectangle of the table in the free part of the view.
  function frame(r, k, glide) {
    const v = view();
    move({ k, x: v.left + v.wide / 2 - k * (r.x + r.w / 2), y: v.top + v.high / 2 - k * (r.y + r.h / 2) }, glide);
  }

  function spotRect(spot) {
    const [x0, y0, x1, y1] = spot.box, s = sheets[spot.side], pad = 5;
    return { x: s.x + x0 * s.w - pad, y: s.y + y0 * s.h - pad, w: (x1 - x0) * s.w + 2 * pad, h: (y1 - y0) * s.h + 2 * pad };
  }

  // A dark cover with a hole in it. Both ends of the move have the same number of points, so the hole slides.
  function shade(r) {
    const W = table.clientWidth, H = table.clientHeight, x0 = r.x + W, y0 = r.y + H, x1 = x0 + r.w, y1 = y0 + r.h;
    dim.style.clipPath = `polygon(evenodd, 0 0, 100% 0, 100% 100%, 0 100%, 0 0, ${x0}px ${y0}px, ${x1}px ${y0}px, ${x1}px ${y1}px, ${x0}px ${y1}px, ${x0}px ${y0}px)`;
  }

  function focus(key, glide = true) {
    aim(sheets.flatMap((s) => s.spots).find((spot) => spot.key === key), glide);
  }

  // spot: a mark on the label, or any {side, box} the user should see up close
  function aim(spot, glide = true) {
    active = (spot && sheets[spot.side] && spot) || null;
    $$(".spot", table).forEach((n) => n.removeAttribute("aria-current"));
    dim.classList.toggle("on", !!active);
    onfocus(active?.key);
    if (!active) return move({ x: 0, y: 0, k: 1 }, glide);
    const v = view(), r = spotRect(active), sharpest = (sheets[active.side].pixels / sheets[active.side].w) * 1.3;
    active.el?.setAttribute("aria-current", "true");
    shade(r);
    frame(r, Math.max(1, Math.min(sharpest, 4, (v.wide * .8) / r.w, (v.high * .5) / r.h)), glide);
    spread();
  }

  function zoom(by) {
    const v = view(), k = Math.max(1, Math.min(6, cam.k * by)), cx = v.left + v.wide / 2, cy = v.top + v.high / 2, f = k / cam.k;
    if (k === 1) return move({ x: 0, y: 0, k: 1 });
    move({ k, x: cx - (cx - cam.x) * f, y: cy - (cy - cam.y) * f });
  }

  // The light crosses the table at a steady speed, like a scanner, so each mark can land as it passes.
  const PASS = 1100;
  function sweep(loop) {
    sweeping?.cancel();
    sweeping = null;
    if (calm.matches) return;
    const from = -light.offsetHeight, to = root.clientHeight;
    light.classList.add("on");
    sweeping = light.animate([{ transform: `translateY(${from}px)` }, { transform: `translateY(${to}px)` }], { duration: loop ? 1900 : PASS, iterations: loop ? Infinity : 1, direction: loop ? "alternate" : "normal", easing: "linear" });
    sweeping.finished.then(() => light.classList.remove("on"), () => {});
  }
  function still() { sweeping?.cancel(); sweeping = null; light.classList.remove("on"); }

  // items: {image, name}. A PDF that has not been read yet has only a name, so it is drawn as a blank sheet.
  async function load(items, enter) {
    const mine = ++turn;
    const made = await Promise.all(items.map(async (item, n) => {
      const el = document.createElement("div");
      el.className = "sheet";
      let ratio = .72, pixels = 1500;
      if (item.image) {
        const img = new Image();
        img.src = item.image;
        img.alt = `Side ${n + 1} of the label`;
        img.draggable = false;
        await img.decode().catch(() => {});
        if (img.naturalWidth) { ratio = img.naturalWidth / img.naturalHeight; pixels = img.naturalWidth; }
        el.append(img);
      } else {
        const name = document.createElement("span");
        name.textContent = item.name;
        el.classList.add("blank");
        el.append(name);
      }
      return { el, ratio, pixels, spots: [] };
    }));
    if (mine !== turn) return;                  // newer files were chosen while these were loading
    sheets = made;
    active = null;
    $$(".sheet", table).forEach((n) => n.remove());
    table.prepend(...sheets.map((s) => s.el));
    dim.classList.remove("on");
    root.classList.toggle("empty", !sheets.length);
    move({ x: 0, y: 0, k: 1 }, false);
    layout();
    if (enter && !calm.matches) sheets.forEach((s, n) => s.el.animate([{ opacity: 0, transform: "translateY(18px) scale(.97)" }, { opacity: 1, transform: "none" }], { duration: 420, delay: n * 70, easing: EASE_OUT, fill: "backwards" }));
    drawSides();
  }

  function drawSides() {
    $("#sides").replaceChildren(...(sheets.length > 1 ? sheets.map((s, n) => {
      const b = document.createElement("button");
      b.type = "button";
      b.innerHTML = `<span>Side </span>${n + 1}`;
      b.setAttribute("aria-label", `Side ${n + 1}`);
      b.addEventListener("click", () => { focus(null, false); const v = view(); frame(s, Math.min(v.wide / s.w, v.high / s.h)); });
      return b;
    }) : []));
  }

  // marks: {key, side, box, tone, numbers, label}
  function mark(marks, land) {
    const before = active?.key;
    for (const s of sheets) { s.spots.forEach((spot) => spot.el.remove()); s.spots = []; }
    for (const m of marks) {
      const s = sheets[m.side];
      if (!s) continue;
      const el = document.createElement("button"), pin = document.createElement("span");
      el.type = "button";
      el.className = `spot ${m.tone}`;
      el.dataset.key = m.key;
      el.setAttribute("aria-label", m.label);
      pin.className = "pin";
      pin.textContent = m.numbers;
      el.append(pin);
      place(el, m.box);
      el.addEventListener("click", (e) => (e.detail && active?.key === m.key ? focus(null) : onpick(m.key)));      // a second tap goes back
      s.el.append(el);
      // on a zoomed label the next number can be out of view, so the view follows the keyboard
      el.addEventListener("focus", () => { if (cam.k > 1.01 && active?.key !== m.key && el.matches(":focus-visible")) focus(m.key, false); });
      s.spots.push({ ...m, el });
      if (land) el.animate([{ opacity: 0, transform: calm.matches ? "none" : "scale(.94)" }, { opacity: 1, transform: "none" }], { duration: 300, delay: calm.matches ? 0 : ((s.y + (m.box[1] + m.box[3]) / 2 * s.h) / root.clientHeight) * PASS, easing: EASE_OUT, fill: "backwards" });
    }
    spread();
    if (before) focus(before, false);
  }

  // Drag to look around. At rest the page keeps its normal touch scrolling.
  let grab = null;
  root.addEventListener("pointerdown", (e) => {
    if (cam.k <= 1.01 || grab || e.button || e.target.closest(".tools, .caption, .spot")) return;
    grab = { id: e.pointerId, x: e.clientX - cam.x, y: e.clientY - cam.y, from: [e.clientX, e.clientY] };
    root.setPointerCapture(e.pointerId);
    root.classList.add("held");
  });
  root.addEventListener("pointermove", (e) => {
    if (grab?.id !== e.pointerId) return;
    const v = view(), within = (at, size, k) => Math.max(size * .5 - size * k, Math.min(size * .5, at));
    move({ k: cam.k, x: within(e.clientX - grab.x, v.w, cam.k), y: within(e.clientY - grab.y, v.h, cam.k) }, false);
  });
  for (const type of ["pointerup", "pointercancel"]) root.addEventListener(type, (e) => {
    const tapped = grab && type === "pointerup" && Math.hypot(e.clientX - grab.from[0], e.clientY - grab.from[1]) < 6;
    grab = null;
    root.classList.remove("held");
    if (tapped && active) focus(null);        // so does a tap beside the mark
  });

  $("#in").addEventListener("click", () => zoom(1.6));
  $("#out").addEventListener("click", () => zoom(1 / 1.6));
  $("#fit").addEventListener("click", () => focus(null));
  new ResizeObserver(() => { layout(); if (active) aim(active, false); else if (cam.k === 1) move(cam, false); }).observe(root);

  return { load, mark, focus, aim, sweep, still, PASS, set onpick(fn) { onpick = fn; }, set onfocus(fn) { onfocus = fn; } };
})();
