// Prompt Amplifier workbench · Apache-2.0 · ML Innovations Research Lab · contributor: Korg (AI assistant)
// Zero dependencies, zero build step. Talks only to the local server that served this page, or, in the
// zero-install demo (docs/), to the in-browser engine in docs/engine.js, which answers the same /api/* calls.
"use strict";

const $ = (sel) => document.querySelector(sel);
const VAR_RE = /\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}/g;
const DRAFT_KEY = "prompt-amplifier:draft";
const EXAMPLE = "Write a blog post about remote work. Make it better than the usual stuff, brief but comprehensive.";

const state = {
  id: null, format: "plain", answers: {}, vars: {}, folder: "", sort: "custom", q: "", favs: false,
  prompts: [], analysis: null, analysisKey: "", chips: [], questionCodes: "", seq: 0,
};

// ── helpers ────────────────────────────────────────────────────────────
async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const res = await (window.PromptAmplifierLocalApi || fetch)(path, init);
  const text = await res.text();
  let data = text;
  if (!opts.raw) { try { data = JSON.parse(text); } catch (_) { /* keep text */ } }
  if (!res.ok) throw new Error((data && data.error) || res.statusText);
  return data;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v !== null && v !== undefined) node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) if (c !== null && c !== undefined) node.append(c);
  return node;
}

let toastTimer = 0;
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 2600);
}

function debounce(fn, ms) {
  let t = 0;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

function rendered() {
  return $("#draft").value.replace(VAR_RE, (m, name) => (state.vars[name] ? state.vars[name] : m));
}

// ── editor ─────────────────────────────────────────────────────────────
function updateCounter() {
  const text = rendered();
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  const chars = [...text].length;
  $("#counter").textContent = words + " words · " + chars + " chars · ~" + Math.ceil(chars / 4) + " tokens";
}

function updateVars() {
  const names = [];
  for (const m of $("#draft").value.matchAll(VAR_RE)) if (!names.includes(m[1])) names.push(m[1]);
  const box = $("#var-inputs");
  const current = [...box.querySelectorAll("input")].map((i) => i.dataset.name).join(",");
  $("#vars").hidden = names.length === 0;
  if (current === names.join(",")) return;
  box.replaceChildren(...names.map((name) => {
    const input = el("input", { class: "input", "data-name": name, placeholder: name, value: state.vars[name] || "" });
    input.addEventListener("input", () => { state.vars[name] = input.value; onDraftChanged(false); });
    return el("label", {}, "{{" + name + "}}", input);
  }));
}

function persistDraft() {
  const data = { id: state.id, title: $("#title").value, folder: $("#folder").value, tags: $("#tags").value,
    body: $("#draft").value, format: state.format, vars: state.vars, answers: state.answers };
  try { localStorage.setItem(DRAFT_KEY, JSON.stringify(data)); } catch (_) { /* private mode */ }
}

function onDraftChanged(dirty = true) {
  updateCounter();
  updateVars();
  persistDraft();
  if (dirty) $("#save-state").textContent = state.id ? "unsaved changes" : "not saved yet";
  analyzeSoon();
}

function setFormat(fmt) {
  state.format = fmt;
  for (const b of document.querySelectorAll("#format-seg button")) b.classList.toggle("on", b.dataset.format === fmt);
}

function loadIntoEditor(p) {
  state.id = p ? p.id : null;
  state.answers = {};
  state.vars = {};
  $("#title").value = p ? p.title : "";
  $("#folder").value = p ? p.folder : "";
  $("#tags").value = p ? p.tags.join(", ") : "";
  $("#draft").value = p ? p.body : "";
  setFormat(p ? p.format : "plain");
  $("#save-state").textContent = p ? "saved" : "";
  state.questionCodes = "";
  renderLibrary();
  onDraftChanged(false);
}

function appendToDraft(text) {
  const d = $("#draft");
  const cur = d.value.replace(/\s+$/, "");
  d.value = cur ? cur + "\n" + text : text;
  d.focus();
  d.setSelectionRange(d.value.length, d.value.length);
  onDraftChanged();
}

function fields() {
  return { title: $("#title").value, body: $("#draft").value, folder: $("#folder").value || "General",
    tags: $("#tags").value, format: state.format };
}

async function save(asCopy = false) {
  try {
    const body = fields();
    let rec;
    if (state.id && !asCopy) {
      rec = await api("/api/library/" + encodeURIComponent(state.id), { method: "PUT", body });
    } else {
      if (asCopy) body.title = (body.title || "Untitled") + " (copy)";
      rec = await api("/api/library", { method: "POST", body });
    }
    state.id = rec.id;
    $("#title").value = rec.title;
    $("#save-state").textContent = "saved";
    persistDraft();
    await loadLibrary();
    toast(asCopy ? "Saved a copy" : "Saved");
  } catch (e) { toast("Save failed: " + e.message, true); }
}

// ── library ────────────────────────────────────────────────────────────
async function loadLibrary() {
  const params = new URLSearchParams({ q: state.q, sort: state.sort, folder: state.folder });
  if (state.favs) params.set("favorites", "1");
  try {
    const data = await api("/api/library?" + params.toString());
    state.prompts = data.prompts;
    renderFolders(data.folders);
    renderLibrary();
  } catch (e) { toast("Library error: " + e.message, true); }
}

function renderFolders(folders) {
  const pills = [el("button", { class: "pill" + (state.folder === "" ? " on" : ""), type: "button", text: "All",
    onclick: () => { state.folder = ""; loadLibrary(); } })];
  for (const f of folders) {
    pills.push(el("button", { class: "pill" + (state.folder === f ? " on" : ""), type: "button", text: f,
      onclick: () => { state.folder = f; loadLibrary(); } }));
  }
  $("#folder-pills").replaceChildren(...pills);
  $("#folder-list").replaceChildren(...folders.map((f) => el("option", { value: f })));
}

function canReorder() {
  return state.sort === "custom" && !state.q && !state.folder && !state.favs;
}

function renderLibrary() {
  const list = $("#lib-list");
  $("#drag-note").textContent = canReorder() ? "Drag cards to reorder." : "Switch to Custom Order with no filter to drag-reorder.";
  if (!state.prompts.length) {
    list.replaceChildren(el("li", { class: "empty", text: "No prompts here yet. Write one and press Save." }));
    return;
  }
  list.replaceChildren(...state.prompts.map((p) => {
    const fav = el("button", { class: "icon" + (p.favorite ? " fav-on" : ""), type: "button", title: "Favorite",
      text: p.favorite ? "★" : "☆", onclick: (ev) => { ev.stopPropagation(); toggleFavorite(p); } });
    const dup = el("button", { class: "icon", type: "button", title: "Duplicate", text: "⧉",
      onclick: (ev) => { ev.stopPropagation(); duplicatePrompt(p); } });
    const del = el("button", { class: "icon", type: "button", title: "Delete", text: "✕",
      onclick: (ev) => { ev.stopPropagation(); removePrompt(p); } });
    const meta = el("div", { class: "card-meta" }, el("span", { class: "tag", text: p.folder }),
      ...p.tags.slice(0, 3).map((t) => el("span", { class: "tag", text: "#" + t })),
      p.variables.length ? el("span", { text: p.variables.length + " slot" + (p.variables.length > 1 ? "s" : "") }) : null,
      el("span", { text: "used " + p.uses + "×" }));
    const card = el("li", { class: "card" + (p.id === state.id ? " active" : ""), draggable: canReorder() ? "true" : "false", "data-id": p.id },
      el("div", { class: "card-title", text: p.title }),
      el("div", { class: "card-snippet", text: p.body.slice(0, 160) }),
      meta, el("div", { class: "card-tools" }, fav, dup, del));
    card.addEventListener("click", () => loadIntoEditor(p));
    wireCardDrag(card);
    return card;
  }));
  // Keep the prompt that is open in the editor in view inside the list (the list scrolls, the page does not).
  const active = list.querySelector(".card.active");
  if (active) {
    const top = active.offsetTop - list.offsetTop;
    if (top < list.scrollTop || top + active.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = Math.max(0, top - 8);
    }
  }
}

async function duplicatePrompt(p) {
  try {
    await api("/api/library/" + encodeURIComponent(p.id) + "/duplicate", { method: "POST", body: {} });
    await loadLibrary();
    toast("Duplicated");
  } catch (e) { toast("Duplicate failed: " + e.message, true); }
}

async function toggleFavorite(p) {
  try {
    await api("/api/library/" + encodeURIComponent(p.id), { method: "PATCH", body: { favorite: !p.favorite } });
    loadLibrary();
  } catch (e) { toast(e.message, true); }
}

async function removePrompt(p) {
  if (!window.confirm('Delete "' + p.title + '"? This cannot be undone.')) return;
  try {
    await api("/api/library/" + encodeURIComponent(p.id), { method: "DELETE" });
    if (state.id === p.id) { state.id = null; $("#save-state").textContent = "not saved yet"; }
    loadLibrary();
    toast("Deleted");
  } catch (e) { toast(e.message, true); }
}

let dragId = null;
function wireCardDrag(card) {
  card.addEventListener("dragstart", (ev) => {
    if (!canReorder()) { ev.preventDefault(); return; }
    dragId = card.dataset.id;
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("application/x-prompt-amplifier-id", dragId);
    card.classList.add("dragging");
  });
  card.addEventListener("dragend", () => {
    dragId = null;
    for (const c of document.querySelectorAll(".card")) c.classList.remove("dragging", "drop-before", "drop-after");
  });
  card.addEventListener("dragover", (ev) => {
    if (!dragId || dragId === card.dataset.id) return;
    ev.preventDefault();
    const r = card.getBoundingClientRect();
    const after = ev.clientY > r.top + r.height / 2;
    card.classList.toggle("drop-after", after);
    card.classList.toggle("drop-before", !after);
  });
  card.addEventListener("dragleave", () => card.classList.remove("drop-before", "drop-after"));
  card.addEventListener("drop", async (ev) => {
    if (!dragId || dragId === card.dataset.id) return;
    ev.preventDefault();
    const after = card.classList.contains("drop-after");
    const ids = state.prompts.map((p) => p.id).filter((id) => id !== dragId);
    ids.splice(ids.indexOf(card.dataset.id) + (after ? 1 : 0), 0, dragId);
    try {
      const data = await api("/api/library/reorder", { method: "POST", body: { ids } });
      state.prompts = data.prompts;
      renderLibrary();
    } catch (e) { toast(e.message, true); }
  });
}

async function exportLibrary(fmt) {
  try {
    const text = await api("/api/export?format=" + fmt, { raw: true });
    const blob = new Blob([text], { type: fmt === "json" ? "application/json" : "text/markdown" });
    const a = el("a", { href: URL.createObjectURL(blob), download: fmt === "json" ? "prompt-library.json" : "prompt-library.md" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (e) { toast("Export failed: " + e.message, true); }
}

async function importLibrary(file) {
  try {
    const content = await file.text();
    const format = /\.(md|markdown)$/i.test(file.name) ? "markdown" : "json";
    const r = await api("/api/import", { method: "POST", body: { content, format, mode: "merge" } });
    toast("Imported " + r.imported + " (" + r.added + " new, " + r.updated + " updated)");
    loadLibrary();
  } catch (e) { toast("Import failed: " + e.message, true); }
}

// ── chips ──────────────────────────────────────────────────────────────
async function loadChips() {
  const data = await api("/api/chips");
  state.chips = data.chips;
  $("#chips").replaceChildren(...state.chips.map((c) => {
    const chip = el("button", { class: "chip", type: "button", draggable: "true", "data-cat": c.category, title: c.text, text: c.label });
    chip.addEventListener("click", () => appendToDraft(c.text));
    chip.addEventListener("dragstart", (ev) => {
      ev.dataTransfer.effectAllowed = "copy";
      ev.dataTransfer.setData("text/plain", c.text);
    });
    return chip;
  }));
}

// ── analysis / coach ───────────────────────────────────────────────────
function currentKey() {
  return JSON.stringify([rendered(), state.format, state.answers]);
}

async function analyzeNow() {
  const seq = ++state.seq;
  const prompt = rendered();
  const key = currentKey();
  if (!prompt.trim()) { renderEmpty(); return; }
  try {
    const a = await api("/api/analyze", { method: "POST", body: { prompt, format: state.format, answers: state.answers } });
    if (seq === state.seq) { state.analysis = a; state.analysisKey = key; renderAnalysis(a); }
  } catch (e) { toast("Analyzer error: " + e.message, true); }
}
const analyzeSoon = debounce(analyzeNow, 220);

// Copy and drag must never hand out an analysis of an older draft (typing is debounced).
async function ensureFresh() {
  if (rendered().trim() && state.analysisKey !== currentKey()) await analyzeNow();
}

const ACTION_TEXT = { pass_through: "Pass-Through", light_polish: "Light Polish", amplify: "Amplify" };

function renderEmpty() {
  state.analysis = null;
  $("#score").textContent = "–";
  $("#gauge-arc").setAttribute("stroke-dasharray", "0 314.16");
  $("#gauge-arc").setAttribute("class", "arc");
  const badge = $("#action-badge");
  badge.className = "badge";
  badge.textContent = "Waiting for a draft";
  $("#summary").textContent = "Start typing. Clear prompts pass straight through; only real gaps get flagged.";
  $("#gaps").replaceChildren();
  $("#gaps-wrap").hidden = true;
  $("#clear-note").hidden = true;
  $("#questions").hidden = true;
  state.questionCodes = "";
  state.analysisKey = "";
  $("#output-text").textContent = "";
  $("#diff").replaceChildren();
  $("#output").classList.add("is-empty");
}

function renderAnalysis(a) {
  const score = a.clarity_score;
  $("#score").textContent = score;
  const arc = $("#gauge-arc");
  arc.setAttribute("stroke-dasharray", (3.1416 * score).toFixed(2) + " 314.16");
  arc.setAttribute("class", "arc " + (score >= 90 ? "good" : score >= 70 ? "warn" : "bad"));
  const badge = $("#action-badge");
  badge.className = "badge " + a.action;
  badge.textContent = ACTION_TEXT[a.action];
  const n = a.gaps.length;
  $("#summary").textContent = a.action === "pass_through"
    ? "Clear and specific. Sending it as-is." + (a.suppressed_gaps.length ? " (" + a.suppressed_gaps.length + " minor note hidden.)" : "")
    : n + " gap" + (n === 1 ? "" : "s") + " worth fixing · task: " + a.task;

  $("#clear-note").hidden = a.action !== "pass_through";
  $("#gaps-wrap").hidden = n === 0;
  $("#gaps-head").textContent = "What to fix (" + n + ")";
  if (a.action === "pass_through") {
    $("#gaps").replaceChildren();
  } else {
    $("#gaps").replaceChildren(...a.gaps.map((g) => el("div", { class: "gap " + g.severity },
      el("div", { class: "gap-head" },
        el("span", {}, el("span", { class: "gap-title", text: g.title }), el("span", { class: "sev", text: g.severity })),
        el("button", { class: "btn small", type: "button", text: "Apply fix", title: "Add this line to your draft",
          onclick: () => appendToDraft(g.fix) })),
      el("p", { text: g.why }),
      el("code", { text: g.fix }))));
  }

  const codes = a.questions.map((q) => q.code).join(",");
  $("#questions").hidden = a.questions.length === 0;
  if (codes !== state.questionCodes) {
    state.questionCodes = codes;
    $("#question-list").replaceChildren(...a.questions.map((q) => {
      const input = el("input", { class: "input", placeholder: "Type a short answer (optional)", value: state.answers[q.code] || "" });
      input.addEventListener("input", () => {
        if (input.value.trim()) state.answers[q.code] = input.value; else delete state.answers[q.code];
        persistDraft();
        analyzeSoon();
      });
      return el("div", {}, el("label", { text: q.question }), input);
    }));
  }

  $("#output-text").textContent = a.amplified;
  $("#output").classList.toggle("is-empty", !a.amplified);
  $("#diff").replaceChildren(...a.diff.map((d) => el("div", {
    class: d.op === "+" ? "add" : d.op === "-" ? "del" : "same", text: (d.op === " " ? "  " : d.op + " ") + d.text })));
  showDiff($("#diff-toggle").checked);
}

function showDiff(on) {
  $("#diff").hidden = !on;
  $("#output-text").hidden = on;
}

function outputText() {
  return state.analysis ? state.analysis.amplified : rendered();
}

async function copyOutput() {
  await ensureFresh();
  const text = outputText();
  if (!text.trim()) { toast("Nothing to copy yet"); return; }
  let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; } catch (_) {
    const ta = el("textarea", {});
    ta.value = text;
    document.body.append(ta);
    ta.select();
    try { ok = document.execCommand("copy"); } catch (__) { ok = false; }
    ta.remove();
  }
  const btn = $("#copy");
  const st = $("#copy-state");
  if (ok) {
    btn.classList.add("done");
    btn.textContent = "Copied ✓";
    st.textContent = "Paste it into any AI chat";
    st.classList.add("show");
    setTimeout(() => { btn.classList.remove("done"); btn.textContent = "Copy prompt"; st.classList.remove("show"); }, 1800);
    if (state.id) api("/api/library/" + encodeURIComponent(state.id) + "/use", { method: "POST", body: {} }).then(loadLibrary).catch(() => {});
  } else {
    toast("Copy was blocked by the browser; select the text and copy it manually.", true);
  }
}

// ── wiring ─────────────────────────────────────────────────────────────
function wire() {
  for (const id of ["#title", "#folder", "#tags"]) $(id).addEventListener("input", () => onDraftChanged());
  const draft = $("#draft");
  draft.addEventListener("input", () => onDraftChanged());
  draft.addEventListener("dragenter", () => draft.classList.add("drop-target"));
  draft.addEventListener("dragleave", () => draft.classList.remove("drop-target"));
  draft.addEventListener("drop", () => { draft.classList.remove("drop-target"); setTimeout(() => onDraftChanged(), 0); });

  for (const b of document.querySelectorAll("#format-seg button")) {
    b.addEventListener("click", () => { setFormat(b.dataset.format); persistDraft(); analyzeNow(); });
  }
  $("#save").addEventListener("click", () => save(false));
  $("#save-copy").addEventListener("click", () => save(true));
  $("#clear").addEventListener("click", () => { loadIntoEditor(null); $("#save-state").textContent = ""; });
  $("#new-prompt").addEventListener("click", () => { loadIntoEditor(null); $("#title").focus(); });
  $("#example").addEventListener("click", () => { loadIntoEditor(null); $("#draft").value = EXAMPLE; onDraftChanged(); });

  $("#lib-search").addEventListener("input", debounce((ev) => { state.q = ev.target.value; loadLibrary(); }, 180));
  $("#lib-sort").addEventListener("change", (ev) => { state.sort = ev.target.value; loadLibrary(); });
  $("#lib-favs").addEventListener("click", (ev) => {
    state.favs = !state.favs;
    ev.currentTarget.setAttribute("aria-pressed", String(state.favs));
    ev.currentTarget.textContent = (state.favs ? "★" : "☆") + " Favorites";
    loadLibrary();
  });
  $("#export-json").addEventListener("click", () => exportLibrary("json"));
  $("#export-md").addEventListener("click", () => exportLibrary("markdown"));
  $("#import-btn").addEventListener("click", () => $("#import-file").click());
  $("#import-file").addEventListener("change", (ev) => { if (ev.target.files[0]) importLibrary(ev.target.files[0]); ev.target.value = ""; });

  $("#diff-toggle").addEventListener("change", (ev) => showDiff(ev.target.checked));
  $("#copy").addEventListener("click", copyOutput);
  const out = $("#output");
  for (const src of [out, $("#drag-handle")]) {
    // Pressing on a drag source flushes any pending analysis so the drag carries the latest text.
    src.addEventListener("pointerdown", () => { ensureFresh(); });
    src.addEventListener("dragstart", (ev) => {
      const text = outputText();
      if (!text.trim()) { ev.preventDefault(); toast("Nothing to drag yet"); return; }
      ev.dataTransfer.effectAllowed = "copy";
      ev.dataTransfer.setData("text/plain", text);
      out.classList.add("dragging");
    });
    src.addEventListener("dragend", () => out.classList.remove("dragging"));
  }

  document.addEventListener("keydown", (ev) => {
    if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) return;
    const key = ev.key.toLowerCase();
    if (key === "s" && !ev.shiftKey) { ev.preventDefault(); save(false); }
    else if (key === "c" && ev.shiftKey) { ev.preventDefault(); copyOutput(); }
  });
}

async function init() {
  wire();
  try {
    const h = await api("/api/health");
    $("#engine").textContent = "engine: " + h.engine + " " + h.version;
  } catch (_) { $("#engine").textContent = "engine: offline?"; }
  await Promise.all([loadChips(), loadLibrary()]);
  const params = new URLSearchParams(location.search);
  const openId = params.get("open");
  if (openId) {
    try {
      loadIntoEditor(await api("/api/library/" + encodeURIComponent(openId)));
      if (params.get("diff") === "1") { $("#diff-toggle").checked = true; }
      return;
    } catch (e) { toast("Could not open " + openId + ": " + e.message, true); }
  }
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(DRAFT_KEY) || "null"); } catch (_) { saved = null; }
  if (saved && (saved.body || saved.title)) {
    state.id = saved.id || null;
    state.vars = saved.vars || {};
    state.answers = saved.answers || {};
    $("#title").value = saved.title || "";
    $("#folder").value = saved.folder || "";
    $("#tags").value = saved.tags || "";
    $("#draft").value = saved.body || "";
    setFormat(saved.format || "plain");
    renderLibrary();
    onDraftChanged(false);
  } else {
    renderEmpty();
  }
}

init();
