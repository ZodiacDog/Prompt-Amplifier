// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//
// Headless-Chrome smoke test for the web workbench. Node 22+ (built-in WebSocket) and Chrome/Chromium;
// no npm packages. It drives a running server over the Chrome DevTools Protocol, checks layout,
// keyboard shortcuts, chips, drag-and-drop and copy, fails on any JS console error, and can save a
// screenshot of the first view.
//
//   node tools/ui_smoke.mjs --url http://127.0.0.1:8765 [--open ID] [--screenshot docs/workbench-preview.png]
//                            [--chrome /usr/bin/google-chrome] [--width 1600 --height 1000]
//   node tools/ui_smoke.mjs --static --page file:///path/to/docs/index.html     (the zero-install demo)
// With --static there is no server: the page's own engine (docs/engine.js) answers /api/* calls, the
// test seeds its prompt through that engine, and it also checks that the library survives a reload.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const args = Object.fromEntries(process.argv.slice(2).reduce((acc, a, i, all) => {
  if (a.startsWith("--")) acc.push([a.slice(2), all[i + 1] && !all[i + 1].startsWith("--") ? all[i + 1] : "1"]);
  return acc;
}, []));
const STATIC = Boolean(args.static);
const BASE = (args.url || "http://127.0.0.1:8765").replace(/\/$/, "");
const PAGE = args.page || BASE + "/";
const ORIGIN = PAGE.startsWith("file:") ? "file://" : new URL(PAGE).origin;
const W = Number(args.width || 1600), H = Number(args.height || 1000);
const CHROME = args.chrome || process.env.CHROME || "google-chrome";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const results = [];
function check(name, ok, detail = "") {
  results.push({ name, ok: Boolean(ok), detail });
  console.log((ok ? "PASS " : "FAIL ") + name + (detail ? " - " + detail : ""));
}

async function api(path, method = "GET", body) {
  if (STATIC) {
    const init = { method, headers: {}, body: body ? JSON.stringify(body) : undefined };
    return js("PromptAmplifierLocalApi(" + JSON.stringify(path) + ", " + JSON.stringify(init) + ").then((r) => r.json())");
  }
  const res = await fetch(BASE + path, { method, headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined });
  return res.json();
}

// ── Chrome + CDP ─────────────────────────────────────────────────────────
const profile = mkdtempSync(join(tmpdir(), "pa-ui-"));
const port = 9400 + Math.floor(Math.random() * 500);
const chrome = spawn(CHROME, ["--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
  "--remote-debugging-port=" + port, "--user-data-dir=" + profile, "--window-size=" + W + "," + H, "about:blank"],
  { stdio: "ignore" });
let wsUrl = null;
for (let i = 0; i < 100 && !wsUrl; i++) {
  try {
    const list = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
    wsUrl = (list.find((t) => t.type === "page") || {}).webSocketDebuggerUrl;
  } catch (_) { /* not up yet */ }
  if (!wsUrl) await sleep(100);
}
if (!wsUrl) { console.error("could not reach Chrome DevTools"); chrome.kill(); process.exit(2); }

const ws = new WebSocket(wsUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let nextId = 0;
const pending = new Map();
const listeners = [];
const consoleErrors = [];
ws.addEventListener("message", (ev) => {
  const msg = JSON.parse(ev.data);
  if (msg.id && pending.has(msg.id)) {
    const { resolve, reject } = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.error) reject(new Error(msg.error.message)); else resolve(msg.result);
    return;
  }
  if (msg.method === "Runtime.exceptionThrown") consoleErrors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
  if (msg.method === "Runtime.consoleAPICalled" && (msg.params.type === "error" || msg.params.type === "assert")) {
    consoleErrors.push(msg.params.args.map((a) => a.value ?? a.description).join(" "));
  }
  if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") consoleErrors.push(msg.params.entry.text + " " + (msg.params.entry.url || ""));
  for (const l of listeners) l(msg);
});
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++nextId;
  pending.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const once = (method, timeout = 3000) => new Promise((resolve, reject) => {
  const t = setTimeout(() => reject(new Error("timeout waiting for " + method)), timeout);
  const l = (msg) => { if (msg.method === method) { clearTimeout(t); listeners.splice(listeners.indexOf(l), 1); resolve(msg.params); } };
  listeners.push(l);
});
async function js(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true, userGesture: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}
async function waitFor(expr, timeout = 4000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) { if (await js(expr)) return true; await sleep(60); }
  return false;
}
const rect = (sel) => js("(() => { const r = document.querySelector(" + JSON.stringify(sel) + ").getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height, cx: r.x + r.width / 2, cy: r.y + r.height / 2, bottom: r.bottom, right: r.right}; })()");
const mouse = (type, x, y, extra = {}) => send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1, ...extra });
async function key(keyName, code, modifiers, keyCode) {
  await send("Input.dispatchKeyEvent", { type: "rawKeyDown", key: keyName, code, modifiers, windowsVirtualKeyCode: keyCode });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: keyName, code, modifiers, windowsVirtualKeyCode: keyCode });
}
// Start a real mouse drag from (x, y) and return the drag data Chrome intercepted.
async function startDrag(x, y) {
  const got = once("Input.dragIntercepted");
  await mouse("mousePressed", x, y);
  for (let i = 1; i <= 6; i++) await mouse("mouseMoved", x + i * 6, y + i * 4, { buttons: 1 });
  return (await got).data;
}
async function dropAt(data, x, y) {
  for (const type of ["dragEnter", "dragOver", "drop"]) await send("Input.dispatchDragEvent", { type, x, y, data });
  await mouse("mouseReleased", x, y);
}

try {
  await Promise.all([send("Runtime.enable"), send("Log.enable"), send("Page.enable")]);
  await send("Emulation.setDeviceMetricsOverride", { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  await send("Emulation.setFocusEmulationEnabled", { enabled: true });
  await send("Browser.grantPermissions", { origin: ORIGIN, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] }).catch(() => {});
  await send("Input.setInterceptDrags", { enabled: true });

  const go = async (url) => { const loaded = once("Page.loadEventFired", 8000); await send("Page.navigate", { url }); await loaded; };
  let openId = args.open;
  if (STATIC) {
    // No server: load the demo once, then add the test prompt through the page's own engine.
    await go(PAGE);
    check("demo engine answers /api/health", (await api("/api/health")).engine === "in-browser JS");
    const seeded = await api("/api/library", "POST", { title: "Remote work blog post", folder: "Blog", tags: ["writing", "draft", "blog"],
      body: "Write a blog post about remote work for my team. Keep it brief but comprehensive, and make it more engaging." });
    openId = seeded.id;
  }
  await go(PAGE + (openId ? "?open=" + encodeURIComponent(openId) : ""));
  check("analysis rendered", await waitFor("document.querySelector('#score').textContent !== '–'", 6000),
    await js("document.querySelector('#score').textContent + ' ' + document.querySelector('#action-badge').textContent"));
  await sleep(500);

  if (args.screenshot) {
    const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    writeFileSync(args.screenshot, Buffer.from(shot.data, "base64"));
    console.log("screenshot " + args.screenshot);
  }

  // Layout: amplified prompt, Copy and Drag reachable without scrolling; library export/import visible.
  for (const sel of ["#copy", "#drag-handle", "#output", "#export-json", "#export-md", "#import-btn", "#save"]) {
    const r = await rect(sel);
    check("visible without scrolling: " + sel, r.w > 0 && r.y >= 0 && r.bottom <= H && r.right <= W,
      "y=" + Math.round(r.y) + " bottom=" + Math.round(r.bottom));
  }
  const coachScroll = await js("document.querySelector('.coach').scrollTop");
  check("coach pane not scrolled for Copy", coachScroll === 0);
  await js("document.querySelector('.coach').scrollTop = 10000");
  await sleep(100);
  const pinned = await rect("#copy");
  const pane = await rect(".coach");
  check("Copy stays pinned while the coach pane scrolls", pinned.y >= pane.y && pinned.bottom <= pane.bottom, "y=" + Math.round(pinned.y));
  await js("document.querySelector('.coach').scrollTop = 0");

  // Ctrl+Shift+C copies the latest amplified prompt (after a fresh edit, before the debounce fires).
  await js("(() => { const d = document.querySelector('#draft'); d.value += '\\nUse 3 examples.'; d.dispatchEvent(new Event('input')); })()");
  await key("C", "KeyC", 2 | 8, 67);
  await waitFor("document.querySelector('#copy').textContent.startsWith('Copied')", 3000);
  const clip = await js("navigator.clipboard.readText()");
  const amplified = await js("state.analysis.amplified");
  check("Ctrl+Shift+C copies the up-to-date amplified prompt", clip === amplified && clip.includes("Use 3 examples."), JSON.stringify(clip.slice(-40)));

  // Ctrl+S saves.
  await js("(() => { const t = document.querySelector('#title'); t.value = t.value + ' v2'; t.dispatchEvent(new Event('input')); })()");
  check("edit marks the draft unsaved", await js("document.querySelector('#save-state').textContent !== 'saved'"));
  await key("s", "KeyS", 2, 83);
  check("Ctrl+S saves", await waitFor("document.querySelector('#save-state').textContent === 'saved'", 3000));

  // Chip click appends its text.
  const chip = await js("(() => { const c = document.querySelector('.chip'); return {label: c.textContent, text: c.title}; })()");
  await js("document.querySelector('.chip').click()");
  check("chip click adds its text", await js("document.querySelector('#draft').value.includes(" + JSON.stringify(chip.text) + ")"), chip.label);

  // Chip drag into the draft (real Chrome drag, dropped into the textarea).
  const chip2 = await js("(() => { const c = document.querySelectorAll('.chip')[2]; return {text: c.title}; })()");
  const c2 = await js("(() => { const r = document.querySelectorAll('.chip')[2].getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()");
  const chipData = await startDrag(c2.x, c2.y);
  const draftR = await rect("#draft");
  await dropAt(chipData, draftR.cx, draftR.y + 20);
  check("chip drag-and-drop into the draft", await waitFor("document.querySelector('#draft').value.includes(" + JSON.stringify(chip2.text) + ")", 2000));

  // Drag-out: the handle and the card carry the amplified prompt as text/plain.
  await waitFor("state.analysisKey === currentKey()", 3000);
  for (const sel of ["#drag-handle", "#output"]) {
    await js("document.querySelector('.coach').scrollTop = 0");
    const r = await rect(sel);
    const data = await startDrag(r.x + 12, r.y + 10);
    const item = (data.items || []).find((i) => i.mimeType === "text/plain");
    await send("Input.dispatchDragEvent", { type: "dragCancel", x: r.x + 40, y: r.y + 30, data });
    await mouse("mouseReleased", r.x + 40, r.y + 30);
    const want = await js("state.analysis.amplified");
    check("drag-out from " + sel + " carries the amplified prompt", item && item.data === want);
  }

  // Apply fix and quick questions.
  const hasGap = await js("!!document.querySelector('.gap button')");
  if (hasGap) {
    const fix = await js("state.analysis.gaps[0].fix");
    await js("document.querySelector('.gap button').click()");
    check("Apply fix adds the fix line to the draft", await js("document.querySelector('#draft').value.includes(" + JSON.stringify(fix) + ")"));
  }
  await js("(() => { const d = document.querySelector('#draft'); d.value = 'What is the capital of France?'; d.dispatchEvent(new Event('input')); })()");
  await waitFor("state.analysis && state.analysis.prompt === 'What is the capital of France?'", 3000);
  check("clear question passes through untouched (zero nag)", await js("state.analysis.action === 'pass_through' && state.analysis.amplified === state.analysis.prompt && !document.querySelector('#clear-note').hidden && document.querySelector('#gaps-wrap').hidden"));
  await js("(() => { const d = document.querySelector('#draft'); d.value = 'Explain quantum computing'; d.dispatchEvent(new Event('input')); })()");
  await waitFor("state.analysis && state.analysis.prompt === 'Explain quantum computing'", 3000);
  check("broad ask gets light polish", await js("state.analysis.action") === "light_polish", await js("state.analysis.gaps.map(g => g.code).join(',')"));
  const qInput = "#question-list input";
  if (await js("!!document.querySelector('" + qInput + "')")) {
    await js("(() => { const i = document.querySelector('" + qInput + "'); i.value = 'curious high school students'; i.dispatchEvent(new Event('input')); })()");
    check("answering a question updates the amplified prompt live",
      await waitFor("document.querySelector('#output-text').textContent.includes('curious high school students')", 3000));
  }
  await js("document.querySelector('#diff-toggle').click()");
  check("Before/After toggle shows the diff", await js("!document.querySelector('#diff').hidden && document.querySelectorAll('#diff .add').length > 0"));
  await js("document.querySelector('#diff-toggle').click()");

  // Library: drag the first card below the second (custom order, no filter).
  await js("document.querySelector('#clear').click()");
  await sleep(200);
  await js("document.querySelector('#lib-list').scrollTop = 0");
  const before = (await api("/api/library?sort=custom")).prompts.map((p) => p.id);
  const cards = await js("[...document.querySelectorAll('#lib-list .card')].slice(0, 2).map(c => { const r = c.getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2, bottom: r.bottom}; })");
  const cardData = await startDrag(cards[0].x - 60, cards[0].y);
  await dropAt(cardData, cards[1].x, cards[1].bottom - 4);
  await sleep(400);
  const after = (await api("/api/library?sort=custom")).prompts.map((p) => p.id);
  check("library card drag-and-drop reorders", after[0] === before[1] && after[1] === before[0], before.slice(0, 2).join(",") + " -> " + after.slice(0, 2).join(","));

  if (STATIC) {
    // The library lives in localStorage: a saved edit and the new order survive a full reload.
    await go(PAGE);
    await waitFor("document.querySelectorAll('#lib-list .card').length > 0", 3000);
    const reloaded = (await api("/api/library?sort=custom")).prompts;
    check("library survives a reload (localStorage)", reloaded[0].id === after[0] && reloaded.some((p) => p.title.endsWith(" v2")),
      reloaded.length + " prompts");
    const md = await js("PromptAmplifierLocalApi('/api/export?format=markdown').then((r) => r.text())");
    const imp = await api("/api/import", "POST", { content: md, format: "markdown", mode: "merge" });
    check("export Markdown then import it back round-trips", imp.imported === reloaded.length && imp.added === 0, JSON.stringify(imp));
  }
  check("zero JS console errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" | "));
} catch (e) {
  check("smoke run completed", false, e.message);
} finally {
  ws.close();
  chrome.kill();
  await sleep(200);
  try { rmSync(profile, { recursive: true, force: true }); } catch (_) { /* Chrome may still hold files */ }
}
const failed = results.filter((r) => !r.ok).length;
console.log(results.length - failed + "/" + results.length + " UI checks passed");
process.exit(failed ? 1 : 0);
