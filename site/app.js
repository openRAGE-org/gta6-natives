// GTA VI native database: reads data/builds.json, data/<build>/index.json and,
// for the detail view, data/<build>/natives/<address>.json. No dependencies.
"use strict";

const REPO = "https://github.com/openRAGE-org/gta6-natives";
const PAGE = 100;
const $ = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat("en");

const state = {
  builds: [],
  build: null,
  rows: [],      // [{address, name, args, returns, calls, scripts}]
  view: [],
  sort: { key: "calls", dir: -1 },
  page: 0,
  startPage: null, // from ?page= until the first render
};

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

// ---- URL state: ?build=..&q=..&args=..&returns=..&named=..&sort=..#0xaddress
function readQuery() {
  const p = new URLSearchParams(location.search);
  $("q").value = p.get("q") || "";
  $("f-named").value = p.get("named") || "";
  const pg = parseInt(p.get("page"), 10);
  if (pg > 1) state.startPage = pg - 1;
  const s = p.get("sort");
  if (s) {
    const [key, dir] = s.split(":");
    if (["address", "name", "args", "returns", "calls", "scripts", "sig"].includes(key)) state.sort = { key, dir: dir === "asc" ? 1 : -1 };
  }
  return p;
}

function writeQuery() {
  const p = new URLSearchParams();
  if (state.build && state.build !== state.builds[0]?.id) p.set("build", state.build);
  for (const [k, id] of [["q", "q"], ["args", "f-args"], ["returns", "f-returns"], ["named", "f-named"]]) {
    if ($(id).value) p.set(k, $(id).value);
  }
  if (!(state.sort.key === "calls" && state.sort.dir === -1)) p.set("sort", `${state.sort.key}:${state.sort.dir > 0 ? "asc" : "desc"}`);
  if (state.page > 0) p.set("page", String(state.page + 1));
  const qs = p.toString();
  history.replaceState(null, "", (qs ? "?" + qs : location.pathname) + location.hash);
}

// ---- Loading
async function loadBuild(id, query) {
  state.build = id;
  const idx = await getJSON(`data/${id}/index.json`);
  const cols = idx.columns;
  state.rows = idx.natives.map((r) => Object.fromEntries(cols.map((c, i) => [c, r[i]])));
  const summary = await getJSON(`data/${id}/summary.json`).catch(() => null);
  renderStats(summary);
  fillSelect("f-args", state.rows.map((r) => r.args), query?.get("args"));
  fillSelect("f-returns", state.rows.map((r) => r.returns), query?.get("returns"));
  update(true);
}

function fillSelect(id, values, wanted) {
  const sel = $(id);
  const keep = wanted ?? sel.value;
  sel.length = 1;
  for (const v of [...new Set(values)].sort((a, b) => a - b)) sel.add(new Option(String(v), String(v)));
  sel.value = [...sel.options].some((o) => o.value === keep) ? keep : "";
}

function renderStats(summary) {
  const named = state.rows.filter((r) => r.name).length;
  const verified = state.rows.filter((r) => r.flag === "verified").length;
  const items = [
    ["Natives", fmt.format(state.rows.length)],
    ["Named", `${fmt.format(named)}`],
    ["Verified", `${fmt.format(verified)}`],
    ["Calls in scripts", summary ? fmt.format(summary.native_calls) : "\u2013"],
    ["Scripts scanned", summary ? fmt.format(summary.scripts_scanned) : "\u2013"],
  ];
  $("stats").innerHTML = items.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("");
}

// ---- Filtering, sorting, paging
function update(resetPage) {
  const q = $("q").value.trim().toLowerCase();
  const fa = $("f-args").value, fr = $("f-returns").value, fn = $("f-named").value;
  const hex = q.replace(/^0x/, "");
  state.view = state.rows.filter((r) => {
    if (fa !== "" && r.args !== +fa) return false;
    if (fr !== "" && r.returns !== +fr) return false;
    if (fn === "named" && !r.name) return false;
    if (fn === "unnamed" && r.name) return false;
    if (fn === "hand" && !r.flag) return false;
    if ((fn === "verified" || fn === "community") && r.flag !== fn) return false;
    if (!q) return true;
    return r.address.slice(2).includes(hex) || (r.name && r.name.toLowerCase().includes(q))
      || (q.includes("(") || q.includes("->")) && r.sig && r.sig.toLowerCase().includes(q);
  });
  const { key, dir } = state.sort;
  state.view.sort((a, b) => {
    let x = a[key], y = b[key];
    if (key === "name") { x = x || "\uffff"; y = y || "\uffff"; }
    return (x < y ? -1 : x > y ? 1 : 0) * dir || (a.address < b.address ? -1 : 1);
  });
  if (resetPage) state.page = 0;
  if (state.startPage != null) { state.page = state.startPage; state.startPage = null; }
  for (const th of document.querySelectorAll("th[scope=col]")) {
    const k = th.querySelector("button").dataset.sort;
    if (k === key) th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending");
    else th.removeAttribute("aria-sort");
  }
  render();
  writeQuery();
}

function render() {
  const pages = Math.max(1, Math.ceil(state.view.length / PAGE));
  state.page = Math.min(state.page, pages - 1);
  const start = state.page * PAGE;
  const slice = state.view.slice(start, start + PAGE);
  $("rows").innerHTML = slice.map((r) => `<tr data-address="${r.address}">
      <td><a href="#${r.address}">${r.address}</a></td>
      <td>${r.name ? `<span class="name">${esc(r.name)}</span>` : `<span class="unnamed">unknown</span>`}${flagBadge(r.flag)}</td>
      <td class="mono sig">${esc(r.sig || "")}</td>
      <td class="num">${r.args}</td>
      <td class="num">${r.returns}</td>
      <td class="num">${fmt.format(r.calls)}</td>
      <td class="num">${fmt.format(r.scripts)}</td>
    </tr>`).join("") || `<tr><td colspan="7" class="muted">No native matches.</td></tr>`;
  $("result-line").textContent = state.view.length === state.rows.length
    ? `${fmt.format(state.rows.length)} natives`
    : `${fmt.format(state.view.length)} of ${fmt.format(state.rows.length)} natives`;
  const open = location.hash.match(/^#(0x[0-9a-f]{8})$/i);
  if (open) markRow(open[1].toLowerCase());
  $("page-input").value = state.page + 1;
  $("page-input").max = pages;
  $("page-total").textContent = `of ${fmt.format(pages)}`;
  $("first").disabled = $("prev").disabled = state.page === 0;
  $("next").disabled = $("last").disabled = state.page >= pages - 1;
}

function row(address) {
  return state.rows.find((r) => r.address === address);
}

function flagBadge(flag) {
  if (flag === "verified") return ` <span class="flag flag-verified" title="Written by hand and checked by a second person">verified</span>`;
  if (flag === "community") return ` <span class="flag flag-community" title="Written by hand, not verified yet">community</span>`;
  return "";
}

function provenanceLine(n) {
  const p = n.provenance;
  if (!p) return "";
  const others = (p.contributors || []).filter((a) => a !== p.author);
  return `<p class="provenance">Last edited by hand by <strong>${esc(p.author)}</strong> on ${esc(p.date)} \u00b7 <a href="${REPO}/commit/${encodeURIComponent(p.commit)}" class="mono">${esc(p.commit.slice(0, 7))}</a>${
    others.length ? `<br>Also by ${others.map(esc).join(", ")}` : ""}${
    ` \u00b7 <a href="${REPO}/commits/main/natives/${encodeURIComponent(state.build)}/natives/${n.address.slice(2)}.json">history</a>`}</p>`;
}

// ---- Detail view
// How an inferred type is written in a signature. "?" marks a weak guess.
function ctype(t, slots) {
  const map = { int: "int", bool: "BOOL", float: "float", int64: "int64", pointer: "Any*", "struct pointer": "struct*",
    string: "const char*", vector3: "Vector3", unknown: "Any" };
  if (map[t]) return map[t];
  if (t === "native result") return slots > 1 ? `Any${8 * slots}` : "Any";
  const m = /^(\d+)-byte value$/.exec(t);
  return m ? `Any${m[1]}` : "Any";
}

function inferredParams(n) {
  return n.inferred?.params || [];
}

// One line per signature: hand-written fields win, the rest comes from the guesses.
function signature(n) {
  const inf = n.inferred || {};
  let ret = n.return_type;
  if (!ret) {
    if (n.returns === 0) ret = "void";
    else if (inf.returns && inf.returns.type !== "unknown") ret = ctype(inf.returns.type, n.returns) + ((inf.returns.confidence ?? 1) < 0.8 ? "?" : "");
    else ret = n.returns === 1 ? "Any" : `Any${8 * n.returns}`;
  }
  const name = n.name || `NATIVE_${n.address.slice(2).toUpperCase()}`;
  const params = [];
  if (n.params?.length) {
    n.params.forEach((p, i) => params.push(`${p.type || "Any"} ${p.name || "p" + i}`));
  } else if (inferredParams(n).length) {
    inferredParams(n).forEach((p, i) => params.push(`${ctype(p.type, p.slots || 1)}${p.type !== "unknown" && p.confidence < 0.8 ? "?" : ""} p${i}`));
  } else {
    for (let i = 0; i < n.args; i++) params.push(`Any p${i}`);
  }
  return `${ret} ${name}(${params.join(", ")});`;
}

const EVIDENCE = {
  int: "integer constant or operation", int01: "the constant 0 or 1", bool: "comparison or logical operation",
  float: "float constant or operation", int64: "64-bit constant", pointer: "address of a variable",
  "struct pointer": "address of a structure that was just filled", string: "text constant",
  vector3: "vector constant, variable or operation", "native result": "the result of another native",
  load: "a variable or field (says nothing about the type)",
  float_use: "used in float operations", int_use: "used in integer operations", bool_use: "used as a condition",
  vec_use: "used as a vector", argument: "passed to another native", stored: "stored in a variable", dropped: "ignored",
};

function evidenceText(ev) {
  return Object.entries(ev || {}).map(([k, v]) => `${fmt.format(v)} \u00d7 ${EVIDENCE[k] || k}`).join("; ");
}

function inferredBlock(n) {
  const inf = n.inferred;
  if (!inf) return "";
  const pct = (c) => `${Math.round((c ?? 0) * 100)} %`;
  const rows = inf.params.map((p, i) => `<tr>
      <td>${i}</td>
      <td class="mono">${esc(ctype(p.type, p.slots || 1))}</td>
      <td>${p.type === "unknown" ? "\u2013" : pct(p.confidence)}</td>
      <td>${p.from ? `from <a class="mono" href="#${p.from}">${p.from}</a> (${pct(p.from_share)})<br>` : ""}<span class="muted">${esc(evidenceText(p.evidence)) || "no calls read"}</span></td>
    </tr>`).join("");
  const r = inf.returns;
  const ret = r ? `<p><strong>Result:</strong> <span class="mono">${esc(ctype(r.type, n.returns))}</span>${r.confidence != null && r.type !== "unknown" ? ` (${pct(r.confidence)})` : ""}${
      r.passed_to ? ` \u00b7 most often passed to <a class="mono" href="#${r.passed_to.native}">${r.passed_to.native}</a> as argument ${r.passed_to.slot}` : ""}<br><span class="muted">${esc(evidenceText(r.evidence)) || "no use read"}</span></p>` : "";
  return `<h3>Inferred from usage <span class="badge">guess</span></h3>
    <p class="muted small">Read from what the scripts pass and how they use the result. Not checked by a person.</p>
    ${inf.params.length ? `<table class="mini"><thead><tr><th>#</th><th>Type</th><th>Sure</th><th>Evidence</th></tr></thead><tbody>${rows}</tbody></table>` : ""}
    ${ret}`;
}

async function openDetail(address) {
  const panel = $("detail");
  const body = $("detail-body");
  const file = address.slice(2).toLowerCase();
  body.innerHTML = `<p class="muted">Loading ${esc(address)}\u2026</p>`;
  showPanel(address);
  let n;
  try {
    n = await getJSON(`data/${state.build}/natives/${file}.json`);
  } catch (e) {
    body.innerHTML = `<h2 id="d-title">${esc(address)}</h2><p>Not in build <code>${esc(state.build)}</code>.</p>`;
    return;
  }
  const params = (n.params || []).length
    ? `<table class="mini"><thead><tr><th>#</th><th>Name</th><th>Type</th><th>Notes</th></tr></thead><tbody>${
        n.params.map((p, i) => `<tr><td>${i}</td><td class="mono">${esc(p.name || "")}</td><td class="mono">${esc(p.type || "")}</td><td>${esc(p.notes || "")}</td></tr>`).join("")
      }</tbody></table>`
    : `<p class="muted">Not described by hand yet. The script itself only tells that ${n.args} argument slot${n.args === 1 ? "" : "s"} (8 bytes each) ${n.args === 1 ? "is" : "are"} passed; a vector or a 16-byte value takes two.</p>`;
  const shapes = n.shapes.length > 1
    ? `<h3>Shapes seen</h3><table class="mini"><thead><tr><th>Args</th><th>Returns</th><th>Calls</th></tr></thead><tbody>${
        n.shapes.map((s) => `<tr><td>${s.args}</td><td>${s.returns}</td><td>${fmt.format(s.calls)}</td></tr>`).join("")}</tbody></table>`
    : "";
  const edit = `${REPO}/edit/main/natives/${encodeURIComponent(state.build)}/natives/${file}.json`;
  body.innerHTML = `
    <h2 id="d-title">${n.name ? esc(n.name) : esc(n.address)}</h2>
    <p class="sub">${n.name ? `<span class="mono">${esc(n.address)}</span> \u00b7 ` : "Name unknown \u00b7 "}build <code>${esc(state.build)}</code>${flagBadge(row(n.address)?.flag)}</p>
    ${provenanceLine(n)}
    <div class="signature">${esc(signature(n))}</div>
    ${!n.params?.length && n.inferred ? `<p class="muted small">Types in the signature are inferred; \u201c?\u201d marks a weak guess.</p>` : ""}
    <h3>Facts from the scripts</h3>
    <dl class="facts">
      <dt>Argument slots</dt><dd>${n.args}</dd>
      <dt>Result slots</dt><dd>${n.returns}</dd>
      <dt>Calls</dt><dd>${fmt.format(n.calls)}</dd>
      <dt>Scripts</dt><dd>${fmt.format(n.scripts)}</dd>
      ${n.return_type ? `<dt>Return type</dt><dd class="mono">${esc(n.return_type)}</dd>` : ""}
    </dl>
    ${shapes}
    ${inferredBlock(n)}
    <h3>Parameters (by hand)</h3>
    ${params}
    <h3>Notes</h3>
    ${n.notes ? `<p class="notes">${esc(n.notes)}</p>` : `<p class="muted">None yet.</p>`}
    <div class="actions">
      <a class="button" href="${edit}">Suggest a name or edit on GitHub</a>
      <button type="button" id="copy-link">Copy link</button>
    </div>`;
  $("copy-link").addEventListener("click", (ev) => {
    navigator.clipboard?.writeText(location.href).then(() => { ev.target.textContent = "Copied"; });
  });
}

function onHash() {
  const m = location.hash.match(/^#(0x[0-9a-fA-F]{1,8})$/);
  if (m) openDetail("0x" + m[1].slice(2).padStart(8, "0").toLowerCase());
  else hidePanel();
}

// The detail panel slides in from the right; the table stays usable beside it.
function showPanel(address) {
  const panel = $("detail");
  panel.hidden = false;
  requestAnimationFrame(() => panel.classList.add("open"));
  $("panel-inner").scrollTop = 0;
  markRow(address);
}

function hidePanel() {
  const panel = $("detail");
  if (panel.hidden) return;
  panel.classList.remove("open");
  markRow(null);
  setTimeout(() => { if (!panel.classList.contains("open")) panel.hidden = true; }, 200);
}

// Width of the panel: drag its left edge or use the arrow keys on it; remembered.
function initResize() {
  const panel = $("detail"), grip = $("panel-resize");
  const clamp = (w) => Math.round(Math.max(320, Math.min(innerWidth - 120, w)));
  const set = (w, save) => {
    panel.style.setProperty("--panel-w", clamp(w) + "px");
    grip.setAttribute("aria-valuenow", String(clamp(w)));
    if (save) try { localStorage.setItem("natives-panel-width", String(clamp(w))); } catch (e) {}
  };
  const saved = parseInt((() => { try { return localStorage.getItem("natives-panel-width"); } catch (e) { return null; } })(), 10);
  if (saved) set(saved, false);
  grip.addEventListener("pointerdown", (ev) => {
    ev.preventDefault();
    grip.setPointerCapture(ev.pointerId);
    panel.classList.add("resizing");
    const move = (e) => set(document.documentElement.clientWidth - e.clientX, false);
    const up = (e) => {
      grip.removeEventListener("pointermove", move);
      grip.removeEventListener("pointerup", up);
      grip.removeEventListener("pointercancel", up);
      panel.classList.remove("resizing");
      set(document.documentElement.clientWidth - e.clientX, true);
    };
    grip.addEventListener("pointermove", move);
    grip.addEventListener("pointerup", up);
    grip.addEventListener("pointercancel", up);
  });
  grip.addEventListener("keydown", (ev) => {
    const step = ev.shiftKey ? 96 : 32;
    if (ev.key === "ArrowLeft") set(panel.offsetWidth + step, true);
    else if (ev.key === "ArrowRight") set(panel.offsetWidth - step, true);
    else return;
    ev.preventDefault();
  });
}

function markRow(address) {
  for (const tr of document.querySelectorAll("tr[aria-current]")) tr.removeAttribute("aria-current");
  if (address) document.querySelector(`tr[data-address="${address}"]`)?.setAttribute("aria-current", "true");
}

function closeDetail() {
  history.replaceState(null, "", location.pathname + location.search);
  hidePanel();
}

// ---- Theme toggle (shared key with openrage.dev)
function initTheme() {
  const btn = document.querySelector(".theme-toggle");
  btn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme")
      || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("openrage-theme", next); } catch (e) {}
  });
}

// ---- Start
async function main() {
  initTheme();
  const query = readQuery();
  let timer;
  $("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => update(true), 120); });
  for (const id of ["f-args", "f-returns", "f-named"]) $(id).addEventListener("change", () => update(true));
  $("build").addEventListener("change", () => loadBuild($("build").value));
  const goTo = (p) => {
    const pages = Math.max(1, Math.ceil(state.view.length / PAGE));
    state.page = Math.max(0, Math.min(pages - 1, p));
    render();
    writeQuery();
    scrollTo({ top: $("table").offsetTop - 80 });
  };
  $("first").addEventListener("click", () => goTo(0));
  $("prev").addEventListener("click", () => goTo(state.page - 1));
  $("next").addEventListener("click", () => goTo(state.page + 1));
  $("last").addEventListener("click", () => goTo(Infinity));
  $("page-form").addEventListener("submit", (ev) => { ev.preventDefault(); goTo(parseInt($("page-input").value, 10) - 1 || 0); });
  $("page-input").addEventListener("change", () => goTo(parseInt($("page-input").value, 10) - 1 || 0));
  initResize();
  for (const b of document.querySelectorAll("th button")) {
    b.addEventListener("click", () => {
      const k = b.dataset.sort;
      state.sort = state.sort.key === k ? { key: k, dir: -state.sort.dir } : { key: k, dir: ["calls", "scripts", "args", "returns"].includes(k) ? -1 : 1 };
      update(false);
    });
  }
  $("rows").addEventListener("click", (ev) => {
    const tr = ev.target.closest("tr[data-address]");
    if (tr && !ev.target.closest("a")) location.hash = tr.dataset.address;
  });
  $("detail-close").addEventListener("click", closeDetail);
  addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !$("detail").hidden) closeDetail();
  });
  addEventListener("hashchange", onHash);

  try {
    state.builds = (await getJSON("data/builds.json")).builds;
  } catch (e) {
    $("result-line").textContent = "The data could not be loaded.";
    return;
  }
  for (const b of state.builds) $("build").add(new Option(`${b.version} \u00b7 ${b.platform}`, b.id));
  const wanted = query.get("build");
  const id = state.builds.some((b) => b.id === wanted) ? wanted : state.builds[0].id;
  $("build").value = id;
  await loadBuild(id, query);
  onHash();
}

main();
