"use strict";
const $ = id => document.getElementById(id);
const PROFILE = ["name","email","phone","location","address","github","linkedin","portfolio","sample"];
const JOB = ["link","company","role","city","posting","research","questions","why"];
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
let view = "details", tab = "resume", cur = null, busy = false, editing = null, keyEdit = null, savedProfile = "", savedDoc = "";

async function api(path, method = "GET", body) {
  const opts = { method, headers: { "X-Requested-With": "resume" } };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  let r;
  try { r = await fetch("/api" + path, opts); } catch { throw new Error("Can't reach the server. Check your connection."); }
  if (r.status === 401 && path !== "/login") { showLogin(); throw new Error("Please sign in again."); }
  if (!r.ok) {
    const j = await r.json().catch(() => ({}));
    throw new Error(typeof j.detail === "string" ? j.detail : "Something went wrong (" + r.status + "). Check the fields are not too long.");
  }
  return (r.headers.get("content-type") || "").includes("application/json") && !r.headers.get("content-disposition") ? r.json() : r.blob();
}
function toast(text, bad) { const t = $("toast"); t.textContent = text; t.className = bad ? "err" : "hint"; }
const guard = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message, true); if (view === "create") status(e.message, true); } };
function status(text, bad) { const s = $("status"); s.textContent = text; s.className = bad ? "err" : "hint"; }
function confirmButton(label, fn) {
  const b = el("button", label);
  b.onclick = () => { if (b.textContent === label) { b.textContent = "Confirm " + label.toLowerCase(); return; } guard(fn)(); };
  return b;
}
function item(title, sub) { const r = el("div", null, "item"), d = el("div"); d.append(el("strong", title), el("small", sub)); r.append(d); return r; }

/* ---------- sign-in ---------- */
function showLogin() { $("app").hidden = true; $("login").hidden = false; }
$("login").onsubmit = async e => {
  e.preventDefault(); $("lMsg").textContent = "";
  try {
    await api("/login", "POST", { email: $("lEmail").value, password: $("lPass").value, code: $("lCode").value });
    $("lPass").value = $("lCode").value = ""; await start();
  } catch (err) { $("lMsg").textContent = err.message; }
};
$("logout").onclick = () => leaveThen(async () => { await flushJob(); await api("/logout", "POST"); location.reload(); });

async function start() {
  let me;
  try { me = await api("/me"); } catch { showLogin(); return; }
  $("login").hidden = true; $("app").hidden = false;
  PROFILE.forEach(f => $(f).value = me.profile[f] || ""); savedProfile = profileNow();
  $("who").textContent = "Signed in as " + me.email;
  $("totpState").textContent = me.totp ? "On. You need a code from your authenticator app to sign in." : "Off. Turning it on protects you if your password leaks.";
  $("totpStart").hidden = $("totpOn").hidden = me.totp; $("totpOff").hidden = !me.totp;
  setFace(me.avatar);
  await show(view);
}
function setFace(has) { for (const i of ["face", "bigface"]) { $(i).hidden = !has; if (has) $(i).src = "/api/avatar?" + Date.now(); } }

/* ---------- unsaved changes ---------- */
const profileNow = () => JSON.stringify(PROFILE.map(f => $(f).value));
const docNow = () => JSON.stringify([$("dTitle").value, $("dKind").value, $("dBody").value]);
const keyNow = () => JSON.stringify([...["kType","kLabel","kKey","kModel","kBase","kPriority"].map(i => $(i).value), $("kOn").checked]);
let savedKey = "";
const keyDirty = () => savedKey !== "" && keyNow() !== savedKey;
function dirty() {
  const d = [];
  if ($("app").hidden) return d;
  if (view === "details") {
    if (profileNow() !== savedProfile) d.push(["your details", saveProfile]);
    if (!$("editor").hidden && docNow() !== savedDoc) d.push(["a document", saveDoc]);
  }
  if (view === "settings" && keyDirty()) d.push(["an API key", saveKey]);
  return d;
}
function leaveThen(go) {
  const d = dirty();
  if (!d.length) return guard(go)();
  $("leaveWhat").textContent = "You haven't saved changes to " + d.map(x => x[0]).join(" and ") + ".";
  const dlg = $("leave");
  $("leaveStay").onclick = () => dlg.close();
  $("leaveSave").onclick = async () => {
    dlg.close();
    try { for (const [, save] of d) await save(); await go(); } catch (e) { toast(e.message, true); }
  };
  $("leaveDrop").onclick = () => {
    dlg.close();
    PROFILE.forEach((f, i) => $(f).value = JSON.parse(savedProfile)[i]); $("editor").hidden = true; resetKey(); guard(go)();
  };
  dlg.showModal();
}
addEventListener("beforeunload", e => { if (dirty().length || jobTimer) e.preventDefault(); });
document.querySelectorAll("[data-v]").forEach(b => b.onclick = () => { if (b.dataset.v !== view) leaveThen(async () => { await flushJob(); await show(b.dataset.v); }); });
async function show(v) {
  view = v; toast("");
  for (const n of ["details","create","history","settings","profile"]) $("v-" + n).hidden = n !== v;
  document.querySelectorAll("nav [data-v]").forEach(b => b.classList.toggle("on", b.dataset.v === v));
  if (v === "details") await loadDocs();
  if (v === "history") await loadApps();
  if (v === "settings") await loadKeys();
  if (v === "create") { render(); await runChecks(); }
}

/* ---------- details and documents ---------- */
async function saveProfile() {
  const snap = profileNow();
  await api("/profile", "PUT", Object.fromEntries(PROFILE.map(f => [f, $(f).value])));
  savedProfile = snap; $("pState").textContent = "Saved."; toast("Details saved.");
}
$("pSave").onclick = guard(saveProfile);
$("pForm").oninput = () => { $("pState").textContent = profileNow() === savedProfile ? "" : "Not saved yet."; };
function openDoc(d) {
  editing = d ? d.id : null;
  $("dTitle").value = d ? d.title : ""; $("dKind").value = d ? d.kind : "About me"; $("dBody").value = d ? d.body : "";
  savedDoc = docNow(); $("editor").hidden = false; $("dTitle").focus();
}
async function saveDoc() {
  if (!$("dBody").value.trim()) throw new Error("Add some text before saving the document.");
  const d = { title: $("dTitle").value.trim() || $("dKind").value, kind: $("dKind").value, body: $("dBody").value };
  $("dSave").disabled = true; toast("Saving and indexing…");
  try { await api(editing ? "/docs/" + editing : "/docs", editing ? "PUT" : "POST", d); } finally { $("dSave").disabled = false; }
  $("editor").hidden = true; toast("Document saved."); await loadDocs();
}
$("addDoc").onclick = () => openDoc(null);
$("dSave").onclick = guard(saveDoc);
$("dCancel").onclick = () => { $("editor").hidden = true; };
async function loadDocs() {
  const docs = await api("/docs"), box = $("docs"); box.textContent = "";
  if (!docs.length) box.append(el("p", "No documents yet.", "hint"));
  for (const d of docs) {
    const r = item(d.title, d.kind + " · " + d.body.split(/\s+/).length + " words · " + new Date(d.updated).toLocaleDateString());
    const e = el("button", "Edit");
    e.onclick = () => { if (!$("editor").hidden && docNow() !== savedDoc) toast("Save or cancel the open document first.", true); else openDoc(d); };
    r.append(e, confirmButton("Delete", async () => { await api("/docs/" + d.id, "DELETE"); if (editing === d.id) $("editor").hidden = true; await loadDocs(); }));
    box.append(r);
  }
}
$("files").onchange = guard(async e => {
  const msgs = [];
  for (const f of [...e.target.files]) {
    toast("Reading " + f.name + "…");
    const form = new FormData(); form.append("file", f);
    try { const r = await api("/upload", "POST", form); msgs.push("Added " + f.name + (r.cut ? " (first part only)" : "") + "."); }
    catch (err) { msgs.push(err.message); }
  }
  e.target.value = ""; toast(msgs.join(" ")); await loadDocs();
});

/* ---------- create: saved automatically ---------- */
let jobTimer = null, checkTimer = null, chain = Promise.resolve();
const pending = {};
function edit(field, value) {
  pending[field] = value; if (cur) cur.data[field] = value;
  clearTimeout(jobTimer); status("Saving…"); jobTimer = setTimeout(() => guard(flushJob)(), 700);
}
function flushJob() {
  clearTimeout(jobTimer); jobTimer = null;
  chain = chain.catch(() => {}).then(async () => {
    if (!Object.keys(pending).length) return;
    const body = { ...pending }; for (const k in body) delete pending[k];
    try {
      if (cur) await api("/apps/" + cur.id, "PUT", body); else cur = await api("/apps", "POST", body);
      status("Saved.");
    } catch (e) { for (const k in body) if (!(k in pending)) pending[k] = body[k]; throw e; }
    clearTimeout(checkTimer); checkTimer = setTimeout(() => guard(runChecks)(), 300);
  });
  return chain;
}
JOB.forEach(f => $(f).oninput = e => edit(f, e.target.value));
$("out").oninput = e => edit(tab, e.target.value);
function render() {
  const d = cur ? cur.data : {};
  JOB.forEach(f => { if (document.activeElement !== $(f)) $(f).value = d[f] || ""; });
  $("out").value = d[tab] || "";
  $("out").placeholder = tab === "answers" ? "Answers to application questions appear here." : "Your document appears here. You can edit it.";
  document.querySelectorAll("[data-tab]").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
  const chat = $("chat"); chat.textContent = "";
  (d.chat || []).forEach(m => chat.append(el("div", m.text, "msg " + m.who))); chat.scrollTop = chat.scrollHeight;
  $("undo").hidden = !d.undo;
}
document.querySelectorAll("[data-tab]").forEach(b => b.onclick = () => { tab = b.dataset.tab; render(); });
function list(box, title, items) { if (!items || !items.length) return; box.append(el("strong", title)); const u = el("ul"); items.forEach(i => u.append(el("li", i))); box.append(u); }
async function runChecks() {
  const box = $("checks"), id = cur && cur.id;
  const c = id ? await api("/apps/" + id + "/check") : null;
  if ((cur && cur.id) !== id) return;
  box.textContent = ""; $("stale").hidden = !(c && c.stale); $("review").disabled = busy || !(c && c.pages);
  if (!c || !c.pages) { box.append(el("p", "Checks appear after your first draft and update as you edit.", "hint")); return; }
  box.append(el("p", c.pages > 1 ? "Resume spills onto page " + c.pages + ". Cut a few lines." : "Resume fits one page (" + c.words + " words).", c.pages > 1 ? "bad" : "good"));
  if (c.keywords.length) {
    box.append(el("p", "Uses " + c.keywords.filter(k => k.used).length + " of " + c.keywords.length + " key terms from the posting."));
    const chips = el("div", null, "chips");
    c.keywords.forEach(k => chips.append(el("span", (k.used ? "✓ " : "") + k.term + (k.used ? "" : k.supported ? " (you have it, not on resume)" : " (not in your background)"), "chip " + (k.used ? "good" : "bad"))));
    box.append(chips);
  }
  list(box, "How strong a match", c.fitNote ? [c.fitNote] : []);
  list(box, "Requirements you don't show yet", c.gaps);
  list(box, "Phrases that sound machine-written", c.stock);
  list(box, "Long bullets to trim", c.long);
  list(box, "Missing from the resume", c.contact);
  list(box, "Still to fill in", c.placeholders ? ["There are [bracketed] notes left in your resume or cover letter."] : []);
}

const STAGES = { write: ["Reading your documents", "Matching the job posting", "Drafting your resume", "Writing the cover letter", "Checking the facts"], send: ["Reading your message", "Thinking", "Updating the draft"], fetch: ["Opening the job link", "Reading the posting", "Looking up the company"], review: ["Reading like a recruiter", "Looking for gaps"] };
async function withLoading(kind, fn) {
  if (busy) return;
  busy = true; let n = 0; const t0 = Date.now();
  const tick = () => $("pillText").textContent = $("stage").textContent = STAGES[kind][Math.min(n++ >> 2, STAGES[kind].length - 1)] + "… " + Math.round((Date.now() - t0) / 1000) + "s";
  tick(); const timer = setInterval(tick, 1200); $("loading").hidden = $("pill").hidden = false; status("");
  const controls = [...$("v-create").querySelectorAll("button,input,textarea"), ...document.querySelectorAll("header button, nav button")];
  controls.forEach(c => c.disabled = true);
  try { await flushJob(); if (!cur) cur = await api("/apps", "POST", {}); await fn(); }
  finally { clearInterval(timer); busy = false; $("loading").hidden = $("pill").hidden = true; controls.forEach(c => c.disabled = false); render(); await runChecks(); }
}
function report(r) {
  const parts = [];
  if (r.provider) parts.push("Answered by " + r.provider + ".");
  if (r.failed && r.failed.length) parts.push("Failed first: " + r.failed.join(" | "));
  if (r.used) parts.push("Used " + r.used + ".");
  if (r.warning) parts.push(r.warning);
  status(parts.join(" ") || "Done.");
}
const generate = (kind, message) => withLoading(kind, async () => {
  const r = await api("/apps/" + cur.id + "/generate", "POST", { message });
  cur = r; $("msg").value = ""; report(r);
});
$("write").onclick = guard(() => generate("write", ""));
$("send").onclick = guard(async () => { const m = $("msg").value.trim(); if (!m) return status("Type a message first.", true); await generate("send", m); });
$("fetch").onclick = guard(async () => {
  if (!$("link").value.trim()) return status("Paste a job link first.", true);
  await withLoading("fetch", async () => { const r = await api("/apps/" + cur.id + "/fetch", "POST"); cur = r; report(r); });
});
$("review").onclick = guard(() => withLoading("review", async () => { const r = await api("/apps/" + cur.id + "/review", "POST"); cur = r; report(r); }));
$("undo").onclick = guard(async () => {
  if (!cur || !cur.data.undo) return;
  await flushJob();
  cur = await api("/apps/" + cur.id, "PUT", cur.data.undo); delete cur.data.undo;
  render(); await runChecks(); status("Restored the earlier version.");
});
$("fresh").onclick = guard(async () => { await flushJob(); cur = null; tab = "resume"; $("msg").value = ""; JOB.forEach(f => $(f).value = ""); render(); await runChecks(); });
function download(blob, name) {
  const a = el("a"); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
document.querySelectorAll("[data-dl]").forEach(b => b.onclick = guard(async () => {
  const text = $("out").value, format = b.dataset.dl;
  if (!text.trim()) return status("There's nothing to download yet.", true);
  const blob = await api("/export", "POST", { text, kind: tab, format });
  const name = [$("name").value, $("company").value, { resume: "Resume", cover: "Cover Letter", answers: "Answers" }[tab]].filter(Boolean).join(" ").replace(/[^\p{L}\p{N} _.-]/gu, "");
  download(blob, name + "." + format);
}));
$("copy").onclick = guard(async () => { await navigator.clipboard.writeText($("out").value); status("Copied."); });

/* ---------- history ---------- */
async function loadApps() {
  const apps = await api("/apps"), box = $("apps"); box.textContent = "";
  if (!apps.length) box.append(el("p", "Nothing yet.", "hint"));
  for (const a of apps) {
    const r = item([a.company, a.role].filter(Boolean).join(", ") || "Untitled resume", new Date(a.updated).toLocaleString() + " · " + a.messages / 2 + " exchanges");
    if (/^https?:\/\//.test(a.link || "")) { const l = el("a", "Job posting"); l.href = a.link; l.target = "_blank"; l.rel = "noopener noreferrer"; r.append(l); }
    const o = el("button", "Open");
    o.onclick = guard(async () => { cur = await api("/apps/" + a.id); tab = "resume"; JOB.forEach(f => $(f).value = ""); status(""); await show("create"); });
    r.append(o, confirmButton("Delete", async () => { await api("/apps/" + a.id, "DELETE"); if (cur && cur.id === a.id) { cur = null; JOB.forEach(f => $(f).value = ""); } await loadApps(); }));
    box.append(r);
  }
}

/* ---------- keys ---------- */
const isLlm = () => ["anthropic", "openai"].includes($("kType").value);
$("kType").onchange = () => { $("kLlm").hidden = !isLlm(); };
function resetKey() {
  keyEdit = null; ["kLabel","kKey","kModel","kBase"].forEach(i => $(i).value = "");
  $("kPriority").value = 1; $("kOn").checked = true; $("kKey").placeholder = ""; $("kCancel").hidden = true; $("kLlm").hidden = !isLlm(); savedKey = keyNow();
}
async function saveKey() {
  const p = { type: $("kType").value, label: $("kLabel").value.trim(), key: $("kKey").value, model: isLlm() ? $("kModel").value : "", base_url: isLlm() ? $("kBase").value : "", priority: Number($("kPriority").value) || 1, enabled: $("kOn").checked };
  if (!p.label) throw new Error("Give the key a name.");
  await api(keyEdit ? "/providers/" + keyEdit.id : "/providers", keyEdit ? "PUT" : "POST", p);
  resetKey(); toast("Key saved."); await loadKeys();
}
$("kSave").onclick = guard(saveKey);
$("kCancel").onclick = resetKey;
async function loadKeys() {
  const rows = await api("/providers"), box = $("providers"); box.textContent = "";
  if (!rows.length) box.append(el("p", "No keys yet. Add an AI key to start writing.", "hint"));
  for (const p of rows) {
    const r = item(p.priority + ". " + p.label, p.type + (p.model ? " · " + p.model : "") + " · key ending " + p.key_hint + (p.enabled ? "" : " · off"));
    const t = el("button", "Test");
    t.onclick = guard(async () => { toast("Testing " + p.label + "…"); await api("/providers/" + p.id + "/test", "POST"); toast(p.label + " works."); });
    const e = el("button", "Edit");
    e.onclick = () => {
      keyEdit = p; $("kType").value = p.type; $("kType").onchange(); $("kLabel").value = p.label; $("kModel").value = p.model;
      $("kBase").value = p.base_url; $("kPriority").value = p.priority; $("kOn").checked = p.enabled; $("kKey").value = "";
      $("kKey").placeholder = "Leave empty to keep the current key"; $("kCancel").hidden = false; savedKey = keyNow();
    };
    r.append(t, e, confirmButton("Delete", async () => { await api("/providers/" + p.id, "DELETE"); if (keyEdit && keyEdit.id === p.id) resetKey(); await loadKeys(); }));
    box.append(r);
  }
}

/* ---------- profile ---------- */
$("avatar").onchange = guard(async e => {
  const f = e.target.files[0]; if (!f) return;
  const form = new FormData(); form.append("file", f);
  try { await api("/avatar", "POST", form); setFace(true); toast("Avatar updated."); } finally { e.target.value = ""; }
});
$("pwSave").onclick = guard(async () => { await api("/password", "POST", { old: $("oldPw").value, new: $("newPw").value }); $("oldPw").value = $("newPw").value = ""; toast("Password changed. Other devices were signed out."); });
$("totpStart").onclick = guard(async () => {
  const r = await api("/totp/setup", "POST");
  $("totpSecret").textContent = "In your authenticator app, add an account with this setup key: " + r.secret; $("totpSecret").hidden = false;
});
for (const [id, action] of [["totpOn", "enable"], ["totpOff", "disable"]]) $(id).onclick = guard(async () => {
  await api("/totp/" + action, "POST", { code: $("totpCode").value }); $("totpCode").value = ""; $("totpSecret").hidden = true;
  await start(); toast("Two-step sign-in turned " + (action === "enable" ? "on." : "off."));
});

resetKey();
start();
