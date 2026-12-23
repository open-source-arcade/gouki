// The resavior explorer: tools/db_serve_page.html's page, minus the server. explorer.json (written by
// tools/db_publish.py) carries the provenance, the table docs and the starter queries; every query runs here, in a
// sql.js-httpvfs worker that reads resavior.sqlite with HTTP Range requests.
"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const fmt = (n) => (n === null || n === undefined) ? "?" : Number(n).toLocaleString("en-US");
const kib = (b) => b < 1048576 ? (b / 1024).toFixed(b < 10240 ? 1 : 0) + " KiB" : (b / 1048576).toFixed(1) + " MiB";

// ---- theme --------------------------------------------------------------------------------------------------
(function () {
  let saved = null;
  try { saved = localStorage.getItem("resavior-theme"); } catch (e) { /* no storage: follow the system */ }
  if (saved) document.documentElement.dataset.theme = saved;
  $("theme").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme ||
      (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("resavior-theme", next); } catch (e) { /* ignore */ }
  });
})();

// ---- the statement guard (cps2/db/readonly.py check_select, ported) -----------------------------------------
const TOKEN = /--[^\n]*|\/\*[\s\S]*?(?:\*\/|$)|'(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`|\[[^\]]*\]/g;
function checkSelect(sql) {
  if (typeof sql !== "string" || !sql.trim()) throw new Error("empty SQL");
  const bare = sql.replace(TOKEN, (m) => (m.slice(0, 2) === "--" || m.slice(0, 2) === "/*") ? " " : "''").trim();
  const body = bare.replace(/[\s;]+$/, "");
  if (body.includes(";")) throw new Error("one statement only: found ';' inside the SQL");
  const first = (body.split(/\s+/)[0] || "").toUpperCase();
  if (!["SELECT", "WITH", "VALUES"].includes(first))
    throw new Error("read-only: the statement must start with SELECT or WITH (it starts with '" + first + "')");
  return sql.replace(/[\s;]+$/, "");
}

// ---- the worker side: installed once with evalCode; `db` is sql.js-httpvfs's database ------------------------
// The readers are cps2/db/query.py's, in JavaScript: same names, arity, big-endian decode, NULL off the end, and
// rule 2's refusal of a view that is not 'code' or 'data'.
function workerSide(db, limits) {
  const TILE = 16;
  const num = (b, o, n, signed) => {
    if (!(b instanceof Uint8Array) || o === null || o === undefined || o < 0 || o + n > b.length) return null;
    let v = 0;
    for (let i = 0; i < n; i++) v = v * 256 + b[o + i];
    if (signed && v >= 2 ** (8 * n - 1)) v -= 2 ** (8 * n);
    return v;
  };
  const roms = new Map();
  const rom = (game, view) => {
    const key = game + "\u0000" + view;
    if (!roms.has(key)) {
      if (view !== "code" && view !== "data") throw new Error("view must be 'code' or 'data' (CLAUDE.md rule 2)");
      const st = db.prepare("SELECT bytes FROM rom WHERE game = ? AND view = ?");
      try { st.bind([game, view]); roms.set(key, st.step() ? st.get()[0] : null); } finally { st.free(); }
    }
    return roms.get(key);
  };
  db.create_function("u8", (b, o) => num(b, o, 1));
  db.create_function("u16", (b, o) => num(b, o, 2));
  db.create_function("s16", (b, o) => num(b, o, 2, true));
  db.create_function("u32", (b, o) => num(b, o, 4));
  db.create_function("rom_u8", (g, v, a) => num(rom(g, v), a, 1));
  db.create_function("rom_u16", (g, v, a) => num(rom(g, v), a, 2));
  db.create_function("rom_s16", (g, v, a) => num(rom(g, v), a, 2, true));
  db.create_function("rom_u32", (g, v, a) => num(rom(g, v), a, 4));
  db.create_function("px", (b, x, y) => (b instanceof Uint8Array && x >= 0 && x < TILE && y >= 0 && y < TILE) ?
    b[y * TILE + x] : null);
  db.exec("PRAGMA query_only = ON");

  // a per-query fetch budget: the lazy file calls requestLimiter(bytes) before every HTTP request. Throwing the
  // emscripten ErrnoError makes SQLite see an I/O error and stop the statement cleanly; the instance is borrowed
  // from httpvfs's own limiter (created with a finite maxBytesToRead so that it throws when asked for too much).
  const lf = db.lazyFiles.get(db.filename).contents;
  const original = lf.requestLimiter;
  let ErrnoError = null;
  try { original(Number.MAX_VALUE); } catch (e) { ErrnoError = e.constructor; }
  const hex = (b, n) => Array.from(b.subarray(0, n), (x) => x.toString(16).padStart(2, "0")).join("");
  const cell = (v) => {
    if (v instanceof Uint8Array) return {$blob: v.length, hex: hex(v, limits.blob_preview)};
    if (typeof v === "string" && v.length > limits.text_max) return {$text: v.length, head: v.slice(0, limits.text_max)};
    return v;
  };
  self.gouki = {
    run(sql, params, limit, budget) {
      const b0 = lf.totalFetchedBytes, r0 = lf.totalRequests, t0 = performance.now();
      let asked = 0, over = false;
      lf.requestLimiter = (bytes) => {
        asked += bytes + 1;
        if (asked > budget) { over = true; throw ErrnoError ? new ErrnoError(6) : new Error("fetch budget"); }
      };
      let st = null;
      try {
        st = db.prepare(sql);
        if (params && params.length) st.bind(params);
        const columns = st.getColumnNames();
        const rows = [];
        while (rows.length <= limit && st.step()) rows.push(st.get().map(cell));
        const truncated = rows.length > limit;
        if (truncated) rows.length = limit;
        return {columns, rows, row_count: rows.length, truncated, limit,
          elapsed_ms: Math.round((performance.now() - t0) * 10) / 10,
          fetched_bytes: lf.totalFetchedBytes - b0 + (lf.totalRequests - r0), requests: lf.totalRequests - r0};
      } catch (e) {
        const msg = over ? "stopped: this query would download more than the fetch budget of " +
          Math.round(budget / 1048576) + " MiB (raise it, or narrow the query)" : String(e.message || e);
        return {error: msg, fetched_bytes: lf.totalFetchedBytes - b0 + (lf.totalRequests - r0),
          requests: lf.totalRequests - r0};
      } finally {
        if (st) st.free();
        lf.requestLimiter = original;
      }
    },
    totals() { return {fetched_bytes: lf.totalFetchedBytes + lf.totalRequests, requests: lf.totalRequests,
                       file_bytes: lf.length, cached_roms: roms.size}; },
  };
  return true;
}

// ---- the engine ---------------------------------------------------------------------------------------------
let EX = null;          // explorer.json
let W = null;           // {db, worker} from createDbWorker
async function start() {
  const r = await fetch("explorer.json", {cache: "no-cache"});
  if (!r.ok) throw new Error("explorer.json: HTTP " + r.status);
  EX = await r.json();
  const abs = (p) => new URL(p, location.href).href;     // the worker resolves URLs against its own script's path
  W = await createDbWorker(
    [{from: "inline", config: {serverMode: "full", url: abs(EX.db), requestChunkSize: 4096,
                                cacheBust: EX.sha256.slice(0, 16)}}],
    abs("vendor/sqlite.worker.js"), abs("vendor/sql-wasm.wasm"), 2 ** 52);
  await W.worker.evalCode("return (" + workerSide.toString() + ")(db, " + JSON.stringify(EX.limits) + ");");
}

async function run(sql, opts) {
  opts = opts || {};
  const limit = Math.max(1, Math.min(Number(opts.limit) || EX.limits.max_rows, EX.limits.hard_max));
  const budget = Math.max(1, Number(opts.budgetMiB) || 64) * 1048576;
  const stmt = opts.trusted ? sql : checkSelect(sql);
  const res = await W.worker.evalCode("return self.gouki.run(" + JSON.stringify(stmt) + ", " +
    JSON.stringify(opts.params || []) + ", " + limit + ", " + budget + ");");
  if (res.error) { const e = new Error(res.error); e.res = res; throw e; }
  return res;
}
const totals = () => W.worker.evalCode("return self.gouki.totals();");
window.resavior = {run, totals, checkSelect, get explorer() { return EX; }, get worker() { return W && W.worker; }, ready: null};

// ---- cells --------------------------------------------------------------------------------------------------
function cellHTML(v, hex) {
  if (v === null || v === undefined) return '<span class="null">NULL</span>';
  if (typeof v === "object") {
    if ("$blob" in v) return '<span class="blob">BLOB ' + fmt(v.$blob) + " B</span> " +
      '<span class="mono">' + esc(v.hex) + (v.$blob * 2 > v.hex.length ? "…" : "") + "</span>";
    if ("$text" in v) return esc(v.head) + ' <span class="blob">… (' + fmt(v.$text) + " chars)</span>";
    return esc(JSON.stringify(v));
  }
  if (typeof v === "number" && Number.isInteger(v)) {
    const h = (v < 0 ? "-0x" : "0x") + Math.abs(v).toString(16).toUpperCase();
    return hex ? '<span title="' + v + '">' + h + "</span>" : (Math.abs(v) >= 256 ? '<span title="' + h + '">' + v + "</span>" : String(v));
  }
  return esc(v);
}
function csvCell(v) {
  if (v === null || v === undefined) return "";
  if (typeof v === "object") v = "$blob" in v ? "BLOB " + v.$blob + " bytes " + v.hex : ("$text" in v ? v.head : JSON.stringify(v));
  const s = String(v);
  return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function renderTable(el, res, opts) {
  opts = opts || {};
  const head = "<tr>" + res.columns.map((c) => {
    const s = opts.sortable ? ' class="sortable" data-col="' + esc(c) + '"' : "";
    const mark = opts.order === c ? " ▲" : (opts.order === "-" + c ? " ▼" : "");
    const t = opts.docs && opts.docs[c] ? ' title="' + esc(opts.docs[c]) + '"' : "";
    return "<th" + s + t + ">" + esc(c) + mark + "</th>";
  }).join("") + "</tr>";
  const body = res.rows.map((r) => "<tr>" + r.map((v) => '<td class="' + (typeof v === "number" ? "n" : "") + '">' +
    cellHTML(v, opts.hex) + "</td>").join("") + "</tr>").join("");
  el.innerHTML = head + body;
}
const fetched = (res) => "fetched " + kib(res.fetched_bytes) + " in " + fmt(res.requests) + " request" +
  (res.requests === 1 ? "" : "s");

// ---- header -------------------------------------------------------------------------------------------------
function drawInfo() {
  const b = EX.build || {};
  const head = b.head ? b.head.slice(0, 10) : null;
  let games = "";
  try { games = JSON.parse(b.games || "[]").join(", "); } catch (e) { games = b.games || ""; }
  $("prov").innerHTML = "<b>" + esc(EX.db) + "</b> · " + fmt(Math.round(EX.bytes / 1048576)) + " MB · sha256 " +
    '<span class="mono">' + esc(EX.sha256.slice(0, 16)) + "…</span> · built " +
    (head ? "at commit <b>" + esc(head) + "</b>" : "(no commit recorded)") + " · published " +
    esc(EX.published_at.replace("T", " ").replace("+00:00", " UTC")) + (games ? " · games: " + esc(games) : "") +
    " · queries capped at " + fmt(EX.limits.hard_max) + " rows · read-only";
  const tables = EX.objects;
  const nt = tables.filter((t) => t.type === "table").length, nv = tables.length - nt;
  const by = Object.fromEntries(tables.map((t) => [t.name, t.rows]));
  const pick = [["character", "characters (rows; is_character marks the 15)"], ["animation", "animations"],
    ["frame", "animation frames"], ["sprite_list", "sprite lists"], ["gfx_tile", "graphics tiles"],
    ["normal_measured", "normals measured"], ["claim", "wiki claims"], ["tiddler", "tiddlers"], ["file", "tracked files"]];
  $("stats").innerHTML = '<div class="stat"><div class="v">' + nt + '</div><div class="k">tables</div></div>' +
    '<div class="stat"><div class="v">' + nv + '</div><div class="k">views</div></div>' +
    pick.filter(([n]) => n in by).map(([n, k]) => '<div class="stat"><div class="v">' + fmt(by[n]) +
      '</div><div class="k">' + esc(k) + "</div></div>").join("");
}

// ---- examples -----------------------------------------------------------------------------------------------
// grouped by category with filter chips, as tools/db_serve_page.html does; categories in explorer.json's order
function drawExamples() {
  const box = $("examples");
  const chips = $("excats");
  box.innerHTML = ""; chips.innerHTML = "";
  const exs = EX.examples;
  const cats = (EX.categories || []).filter((c) => exs.some((e) => e.category === c));
  exs.forEach((e) => { if (!cats.includes(e.category)) cats.push(e.category); });
  const show = (cat) => {
    chips.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.cat === cat));
    box.querySelectorAll(".excat").forEach((g) => g.classList.toggle("hidden", cat !== "All" && g.dataset.cat !== cat));
  };
  ["All"].concat(cats).forEach((c) => {
    const b = document.createElement("button");
    b.className = "chip"; b.dataset.cat = String(c);
    b.textContent = c === "All" ? "All (" + exs.length + ")" : c + " (" + exs.filter((e) => e.category === c).length + ")";
    b.addEventListener("click", () => show(String(c)));
    chips.appendChild(b);
  });
  const grids = {};
  cats.forEach((cat) => {
    const g = document.createElement("section");
    g.className = "excat"; g.dataset.cat = String(cat);
    if (cat) g.innerHTML = '<h3 class="cathead">' + esc(cat) + "</h3>";
    grids[cat] = document.createElement("div");
    grids[cat].className = "ex";
    g.appendChild(grids[cat]);
    box.appendChild(g);
  });
  exs.forEach((ex) => {
    const d = document.createElement("div");
    d.className = "card";
    d.innerHTML = "<h3>" + esc(ex.title) + "</h3><p>" + esc(ex.why) + '</p><details><summary>SQL</summary><pre>' +
      esc(ex.sql) + '</pre></details><div class="row"><button class="pri">Run</button><span class="status">' +
      fmt(ex.expect.row_count) + " row" + (ex.expect.row_count === 1 ? "" : "s") + " at publish</span></div>";
    d.querySelector("button").addEventListener("click", () => {
      $("sql").value = ex.sql;
      runQuery();
      $("runner").scrollIntoView({behavior: "smooth"});
    });
    grids[ex.category].appendChild(d);
  });
  show("All");
}

// ---- runner -------------------------------------------------------------------------------------------------
let last = null;
let busy = Promise.resolve();
function serial(fn) { const p = busy.then(fn, fn); busy = p.catch(() => {}); return p; }
async function runQuery() {
  const sql = $("sql").value;
  if (!sql.trim() || !W) return;
  $("run").disabled = true;
  $("qerr").classList.add("hidden");
  $("qstatus").textContent = "running in your browser…";
  const t0 = performance.now();
  try {
    const res = await serial(() => run(sql, {limit: $("limit").value, budgetMiB: $("budget").value}));
    last = res;
    renderTable($("qres"), res, {hex: $("hex").checked});
    $("qwrap").classList.remove("hidden");
    $("csv").disabled = false;
    $("qstatus").textContent = fmt(res.row_count) + " row" + (res.row_count === 1 ? "" : "s") +
      (res.truncated ? " (stopped at the row cap of " + fmt(res.limit) + "; there are more)" : "") +
      " · " + Math.round(performance.now() - t0) + " ms · " + fetched(res);
  } catch (e) {
    last = null;
    $("qwrap").classList.add("hidden");
    $("csv").disabled = true;
    $("qerr").textContent = e.message + (e.res ? "\n(" + fetched(e.res) + ")" : "");
    $("qerr").classList.remove("hidden");
    $("qstatus").textContent = "";
  } finally { $("run").disabled = false; drawEngine(); }
}
$("run").addEventListener("click", runQuery);
$("sql").addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); runQuery(); }
});
$("hex").addEventListener("change", () => {
  if (last) renderTable($("qres"), last, {hex: $("hex").checked});
  drawBrowse();
});
$("csv").addEventListener("click", () => {
  if (!last) return;
  const lines = [last.columns.map(csvCell).join(",")].concat(last.rows.map((r) => r.map(csvCell).join(",")));
  const blob = new Blob([lines.join("\r\n") + "\r\n"], {type: "text/csv"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "resavior-query.csv";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 0);
});
async function drawEngine() {
  if (!W) return;
  try {
    const t = await totals();
    $("engine").textContent = "this tab has fetched " + kib(t.fetched_bytes) + " of " + kib(t.file_bytes) +
      " in " + fmt(t.requests) + " range requests";
  } catch (e) { /* the footer is a convenience */ }
}

// ---- explorer -----------------------------------------------------------------------------------------------
const FILTER = /^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(!=|<=|>=|=|<|>|~)\s*([\s\S]*?)\s*$/;
const NUMBER = /^-?(?:0[xX][0-9a-fA-F]+|\d+)$/;
const qi = (s) => '"' + s.replace(/"/g, '""') + '"';
let lastBrowse = null;
const state = {name: null, offset: 0, limit: 50, order: null, filter: ""};
function drawBrowse() {
  if (!lastBrowse || !$("bres")) return;
  renderTable($("bres"), lastBrowse.res, {sortable: true, order: state.order, docs: lastBrowse.docs, hex: $("hex").checked});
  $("bres").querySelectorAll("th.sortable").forEach((th) => th.addEventListener("click", () => {
    const c = th.dataset.col;
    state.order = state.order === c ? "-" + c : c;
    state.offset = 0;
    browse(false);
  }));
}
function drawList() {
  const f = $("tfilter").value.trim().toLowerCase();
  const list = $("tlist");
  list.querySelectorAll(".item,.grp").forEach((x) => x.remove());
  ["table", "view"].forEach((ty) => {
    const ts = EX.objects.filter((t) => t.type === ty && (!f || t.name.includes(f)));
    if (!ts.length) return;
    list.insertAdjacentHTML("beforeend", '<div class="grp">' + ty + "s</div>");
    ts.forEach((t) => {
      const d = document.createElement("div");
      d.className = "item" + (t.name === state.name ? " sel" : "");
      d.title = t.about || (t.builder ? "builder " + t.builder : "");
      d.innerHTML = "<span>" + esc(t.name) + '</span><span class="c">' + fmt(t.rows) + "</span>";
      d.addEventListener("click", () => openTable(t.name));
      list.appendChild(d);
    });
  });
}
$("tfilter").addEventListener("input", drawList);
function openTable(name) {
  Object.assign(state, {name: name, offset: 0, order: null, filter: ""});
  drawList();
  return browse(true);
}
// the same SQL tools/db_serve.py's browse() builds: filters ANDed, `~` is LIKE %value%, 12 or 0x12D40A a number
function browseSQL(s) {
  const cols = s.cols.map((c) => c.name);
  const where = [], params = [];
  state.filter.split("&&").map((x) => x.trim()).filter(Boolean).forEach((f) => {
    const m = FILTER.exec(f);
    if (!m) throw new Error("filter '" + f + "' is not <column><op><value>");
    const [, col, op, val] = m;
    if (!cols.includes(col)) throw new Error(state.name + " has no column '" + col + "'");
    if (op === "~") { where.push(qi(col) + " LIKE ?"); params.push("%" + val + "%"); return; }
    if (val.toUpperCase() === "NULL" && (op === "=" || op === "!=")) {
      where.push(qi(col) + " IS " + (op === "!=" ? "NOT " : "") + "NULL");
      return;
    }
    where.push(qi(col) + " " + op + " ?");
    params.push(NUMBER.test(val) && !/^-?0\d/.test(val) ?
      (val.startsWith("-") ? -1 : 1) * Number(val.replace(/^-/, "")) : val);
  });
  let sql = "SELECT * FROM " + qi(state.name);
  if (where.length) sql += " WHERE " + where.join(" AND ");
  const base = sql;
  if (state.order) {
    const col = state.order.replace(/^-/, "");
    if (!cols.includes(col)) throw new Error(state.name + " has no column '" + col + "' to order by");
    sql += " ORDER BY " + qi(col) + (state.order.startsWith("-") ? " DESC" : "");
  }
  return {sql: sql + " LIMIT " + state.limit + " OFFSET " + state.offset, count: where.length ? "SELECT count(*) FROM (" + base + ")" : null, params};
}
async function browse(fresh) {
  const pane = $("pane");
  const s = EX.objects.find((o) => o.name === state.name);
  const showErr = (msg) => {
    const old = pane.querySelector(".err.browse");
    if (old) old.remove();
    pane.insertAdjacentHTML(fresh ? "afterbegin" : "beforeend", '<div class="err browse">' + esc(msg) + "</div>");
  };
  let res, total = s.rows, q;
  try {
    q = browseSQL(s);
    res = await serial(() => run(q.sql, {params: q.params, limit: state.limit, budgetMiB: $("budget").value, trusted: true}));
    if (q.count) {
      try {
        total = (await serial(() => run(q.count, {params: q.params, budgetMiB: $("budget").value, trusted: true}))).rows[0][0];
      } catch (e) { total = null; }       // too big to count inside the fetch budget: unknown, not zero
    }
  } catch (e) { showErr(e.message + (e.res ? " (" + fetched(e.res) + ")" : "")); drawEngine(); return; }
  const docs = Object.fromEntries(s.cols.map((c) => [c.name, (c.type ? c.type + " — " : "") + (c.comment || "")]));
  const from = res.row_count ? state.offset + 1 : 0, to = state.offset + res.row_count;
  pane.innerHTML =
    '<div class="top"><h3 class="mono" style="font-size:17px">' + esc(state.name) + ' <span class="muted" style="font-size:13px">' +
    esc(s.type) + (s.builder ? " · builder " + esc(s.builder) : "") + '</span></h3><button id="toq">Query this ' + esc(s.type) + "</button></div>" +
    (s.about ? '<p class="about">' + esc(s.about) + "</p>" : "") +
    '<details class="cols"' + (fresh ? " open" : "") + "><summary>" + s.cols.length + ' columns</summary><div class="wrap" style="max-height:none">' +
    "<table><tr><th>column</th><th>type</th><th>what it holds</th></tr>" + s.cols.map((c) =>
      '<tr><td class="mono">' + esc(c.name) + ((s.pk || []).includes(c.name) ? '<span class="pk">PK</span>' : "") + '</td><td class="muted">' +
      esc(c.type || "") + "</td><td>" + esc(c.comment || "") + "</td></tr>").join("") + "</table></div>" +
    (s.sql ? "<pre>" + esc(s.sql) + "</pre>" : "") + "</details>" +
    '<div class="bar"><input type="text" id="bfilter" style="flex:1;min-width:220px" placeholder="filter: char_id=1 && name~Dem && addr>=0x12D000" value="' +
    esc(state.filter) + '"><button id="bapply">Filter</button>' +
    '<button id="bprev">◀</button><button id="bnext">▶</button><span class="status" id="bstatus">rows ' + fmt(from) + "–" + fmt(to) +
    " of " + fmt(total) + " · " + fetched(res) + " · click a column to sort</span></div>" +
    '<div class="wrap"><table id="bres"></table></div>';
  lastBrowse = {res: res, docs: docs};
  drawBrowse();
  $("bprev").disabled = state.offset === 0;
  $("bnext").disabled = total !== null && total !== undefined ? to >= total : !res.truncated && res.row_count < state.limit;
  $("bprev").addEventListener("click", () => { state.offset = Math.max(0, state.offset - state.limit); browse(false); });
  $("bnext").addEventListener("click", () => { state.offset += state.limit; browse(false); });
  const apply = () => { state.filter = $("bfilter").value; state.offset = 0; browse(false); };
  $("bapply").addEventListener("click", apply);
  $("bfilter").addEventListener("keydown", (e) => { if (e.key === "Enter") apply(); });
  $("toq").addEventListener("click", () => {
    $("sql").value = "SELECT * FROM " + qi(state.name) + (state.order ? " ORDER BY " + qi(state.order.replace(/^-/, "")) +
      (state.order.startsWith("-") ? " DESC" : "") : "") + " LIMIT 100";
    $("runner").scrollIntoView({behavior: "smooth"});
    $("sql").focus();
  });
  drawEngine();
}
window.resavior.openTable = openTable;
window.resavior.browseState = state;

window.resavior.ready = (async () => {
  try {
    await start();
    drawInfo();
    drawExamples();
    drawList();
    $("run").disabled = false;
    drawEngine();
    return true;
  } catch (e) {
    $("prov").innerHTML = '<span class="stale">could not start: ' + esc(e.message) + "</span>";
    throw e;
  }
})();
