// Front-end for the local Form 135 helper. All user data lives in this page, and storage.js
// keeps a copy in this browser; the local server is stateless.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const state = {
  meta: null,
  step: 1,
  docs: [],        // {id, name, status, doc_type_he, error, warnings}
  employers: [],   // {id, docId, source_file, employer_name, employer_tax_file, employee_id, tax_year, issuer_he, fields, found, warnings}
  renamed: Object.create(null),   // institution number, or the name as read -> the name the user corrected
  receipts: [],    // {id, docId, source_file, institution_number, date, amount, include}
  year: null,
  yearTouched: false,
  checks: new Set(),   // Form 135 boxes marked by the user
  credits: {},         // credit-point numbers and dates, by key
  amounts: {},         // extra Form 135 amounts, by code
  autoAmounts: {},     // the part of them that was read from documents, by code
  children: [],        // {id, docId, birth_date, place}
  autoId: "",          // filer ID copied from a 106: a guess until the user or an appendix confirms it
  signatures: {},      // "filer" / "spouse" -> cleaned PNG; only the PDF request carries them
  calc: null,          // totals of the receipts
  sim: null,           // {result, partial, inputs, time}: the last calculation of the official simulator
};
let nextId = 1;

// ---------- helpers ----------
const money = new Intl.NumberFormat("he-IL", { style: "currency", currency: "ILS", maximumFractionDigits: 0 });
const fmt = (n) => money.format(n || 0);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const file = (name) => `<bdi class="file">${esc(name)}</bdi>`;
const parseNum = (s) => {
  const t = String(s ?? "").replace(/[,\s₪]/g, "");
  if (t === "") return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
};
const showNum = (n) => (n === null || n === undefined ? "" : new Intl.NumberFormat("he-IL", { maximumFractionDigits: 2 }).format(n));

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), 3500);
}

function validIsraeliId(id) {
  if (!/^\d{5,9}$/.test(id)) return false;
  const s = id.padStart(9, "0");
  let sum = 0;
  for (let i = 0; i < 9; i++) {
    let d = Number(s[i]) * (i % 2 ? 2 : 1);
    sum += d > 9 ? d - 9 : d;
  }
  return sum % 10 === 0;
}

// A text input for money: shows thousands separators, empty means "not set".
function moneyInput(value, onChange, placeholder = "0") {
  const input = document.createElement("input");
  input.type = "text";
  input.inputMode = "decimal";
  input.dir = "ltr";
  input.placeholder = placeholder;
  input.value = showNum(value);
  input.addEventListener("input", () => {
    input.classList.toggle("invalid", input.value.trim() !== "" && parseNum(input.value) === null);
    onChange(parseNum(input.value));
  });
  input.addEventListener("blur", () => {
    const n = parseNum(input.value);
    if (n !== null) input.value = showNum(n);
  });
  return input;
}

// ---------- stepper ----------
function renderStepper() {
  const nav = $("#stepper");
  nav.innerHTML = "";
  $$(".step").forEach((sec) => {
    const n = Number(sec.dataset.step);
    const b = document.createElement("button");
    b.className = n === state.step ? "active" : n < state.step ? "done" : "";
    b.innerHTML = `<span class="num">${n < state.step ? "✓" : n}</span><span class="label">${sec.dataset.title}</span>`;
    b.onclick = () => go(n);
    nav.appendChild(b);
  });
  $("#prevStep").style.visibility = state.step === 1 ? "hidden" : "";
  $("#nextStep").style.visibility = state.step === 5 ? "hidden" : "";
}

function go(n) {
  state.step = Math.max(1, Math.min(5, n));
  $$(".step").forEach((s) => (s.hidden = Number(s.dataset.step) !== state.step));
  renderStepper();
  renderCouple();
  renderDocs();
  if (state.step === 2) renderIncome();
  if (state.step === 3) renderDonations();
  if (state.step === 4) { renderChildren(); syncChecks(); renderBank(); }
  if (state.step === 5) renderSummary();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

// ---------- the sections of the current page ----------
const sections = { list: [], key: "", picked: null };

function buildSections() {
  const heads = $$(`.step[data-step="${state.step}"] :is(h2, h3, .amount-group > summary)`).filter((h) => h.offsetParent);
  const title = (h) => {
    const c = h.cloneNode(true);
    c.querySelectorAll(".count, .badge").forEach((x) => x.remove());
    return c.textContent.trim();
  };
  const list = heads.map((el) => ({ el, title: title(el), inner: el.tagName !== "H2" && !!el.closest(".card") })).filter((s) => s.title);
  const key = state.step + list.map((s) => `${s.inner}${s.title}`).join("|");
  sections.list = list;                              // the page is drawn again often: the elements change, the titles do not
  if (key !== sections.key) {
    sections.key = key;
    sections.picked = null;
    $("#sections").replaceChildren(...(list.length < 2 ? [] : list.map((s, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = s.title;
      b.classList.toggle("inner", s.inner);
      b.onclick = () => { sections.picked = i; showSection(sections.list[i].el); markSection(); };
      return b;
    })));
  }
  markSection();
}

const barBottom = () => $(".step-bar").offsetHeight;
function showSection(head) {
  if (head.tagName === "SUMMARY") head.parentElement.open = true;
  window.scrollTo({ top: head.getBoundingClientRect().top + scrollY - barBottom() - 24, behavior: "smooth" });
}

function markSection() {
  const nav = $("#sections"), buttons = [...nav.children];
  if (!buttons.length) return;
  const atEnd = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 4;
  let now = sections.picked;                         // a short last section cannot reach the top, so a click decides
  if (now === null) now = atEnd ? buttons.length - 1 : Math.max(0, sections.list.findLastIndex((s) => s.el.getBoundingClientRect().top <= barBottom() + 60));
  buttons.forEach((b, i) => {
    b.classList.toggle("active", i === now);
    if (i === now) b.setAttribute("aria-current", "true");
    else b.removeAttribute("aria-current");
  });
  const box = nav.getBoundingClientRect(), at = buttons[now].getBoundingClientRect();
  if (at.left < box.left || at.right > box.right) nav.scrollLeft += at.left + at.width / 2 - box.left - box.width / 2;
  if (at.top < box.top || at.bottom > box.bottom) nav.scrollTop += at.top + at.height / 2 - box.top - box.height / 2;
}

let sectionsDue = 0;
function sectionsLater() {
  if (!sectionsDue) sectionsDue = requestAnimationFrame(() => { sectionsDue = 0; buildSections(); });
}
new MutationObserver(sectionsLater).observe($("main"), { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "open"] });
addEventListener("scroll", markSection, { passive: true });
addEventListener("resize", sectionsLater);
for (const kind of ["wheel", "touchmove", "keydown"]) addEventListener(kind, () => { sections.picked = null; }, { passive: true });
addEventListener("pointerdown", (e) => { if (!e.target.closest?.("#sections")) sections.picked = null; });

$("#nextStep").onclick = () => go(state.step + 1);
$("#prevStep").onclick = () => go(state.step - 1);

// ---------- 1. documents ----------
const dz = $("#dropzone");
dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
dz.addEventListener("dragleave", () => dz.classList.remove("over"));
dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("over"); upload([...e.dataTransfer.files]); });
$("#fileInput").addEventListener("change", (e) => { upload([...e.target.files]); e.target.value = ""; });

// A file dropped beside a drop area would replace the page with the file
for (const type of ["dragover", "drop"]) window.addEventListener(type, (e) => { if (e.dataTransfer?.types.includes("Files")) e.preventDefault(); });

// hint: the area the files were dropped on, used when the kind of document is not recognized
async function upload(files, hint = "") {
  const hashes = await Promise.all(files.map(fileHash));
  await Promise.all(files.map((f, i) => {
    const doc = { id: nextId++, name: f.name, file: f, hash: hashes[i], hint, status: "loading" };
    const same = state.docs.find((d) => doc.hash && d.hash === doc.hash && d.error_code !== "duplicate");
    state.docs.push(doc);
    if (!same) return sendDoc(doc);
    // the same file under another name would count its amounts twice
    Object.assign(doc, { status: "done", doc_type: "unknown", doc_type_he: "כפול", error_code: "duplicate", warnings: [],
                         error: `זה אותו קובץ כמו ${same.name}, ולכן הוא לא נספר שוב.` });
    renderDocs();
  }));
}

async function fileHash(f) {
  try {
    const digest = await crypto.subtle.digest("SHA-256", await f.arrayBuffer());
    return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch {
    return "";      // unreadable here: let the server report it
  }
}

// ---------- viewing an uploaded document ----------
// Shown from the copy this page holds; nothing is sent anywhere. The type follows
// the extension, so a file can never open as a web page.
const VIEW_TYPES = { pdf: "application/pdf", jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png" };
const viewType = (doc) => VIEW_TYPES[doc.name.split(".").pop().toLowerCase()];

function viewButton(docId) {
  const doc = state.docs.find((d) => d.id === docId);
  return doc?.file && viewType(doc) ? ` <button type="button" class="view-btn" data-view="${docId}">צפייה במסמך</button>` : "";
}

function openDoc(docId) {
  const doc = state.docs.find((d) => d.id === docId);
  if (doc) openViewer(new Blob([doc.file], { type: viewType(doc) }), doc.name);
}

function openViewer(blob, name) {
  const url = URL.createObjectURL(blob);
  if (viewer.out && !viewer.out.closed) {         // the user works with a separate window: show it there
    showOutside(url);
    return;
  }
  const view = document.createElement(blob.type === "application/pdf" ? "iframe" : "img");
  view.src = url;
  view.title = view.alt = name;
  $("#viewerName").innerHTML = file(name);
  $("#viewerBody").replaceChildren(view);
  replaceUrl(url);
  // not a modal window: the form stays usable next to the document
  if (!$("#viewer").open) { $("#viewer").show(); placeViewer(viewer.docked); }
}

// ---------- the viewer's place: next to the form, or wherever it is dragged ----------
const viewer = { url: "", docked: true, out: null };

function replaceUrl(url) {
  const old = viewer.url;
  viewer.url = url;
  if (old && old !== url) setTimeout(() => URL.revokeObjectURL(old), 60000);
}

// a real window, which can be moved to another screen; the next documents open in the same one
function showOutside(url) {
  const size = `popup,width=${Math.min(900, screen.availWidth)},height=${Math.min(1000, screen.availHeight - 60)}`;
  const isOpen = viewer.out && !viewer.out.closed;
  if (isOpen) viewer.out.location.replace(url);
  else viewer.out = window.open(url, "", size);
  if (!viewer.out) return toast("הדפדפן חסם את החלון. אפשר לאשר חלונות קופצים לכתובת הזו ולנסות שוב.");
  viewer.out.focus();
  replaceUrl(url);
  if ($("#viewer").open) closeViewer();
}
$("#viewerOut").onclick = () => showOutside(viewer.url);
const viewerFits = () => innerWidth >= 1100;       // room for the form and the document side by side

function placeViewer(docked) {
  const box = $("#viewer");
  viewer.docked = docked;
  if (docked) box.removeAttribute("style");
  box.classList.toggle("docked", docked);
  $("#viewerDock").hidden = docked;
  makeRoom();
}

function makeRoom() {
  const box = $("#viewer"), beside = box.open && viewer.docked;
  document.body.classList.toggle("viewing", beside && viewerFits());
  document.body.style.marginLeft = beside && viewerFits() ? `${box.offsetWidth + 8}px` : "";
  document.body.style.marginBottom = beside && !viewerFits() ? `${box.offsetHeight}px` : "";
}

function closeViewer() {
  $("#viewer").close();
  $("#viewerBody").replaceChildren();
  makeRoom();
}

$("#viewer header").onpointerdown = (e) => {
  if (e.button || e.target.closest("a, button")) return;
  const box = $("#viewer"), bar = e.currentTarget, from = box.getBoundingClientRect();
  bar.setPointerCapture(e.pointerId);
  box.classList.add("moving");                      // the document itself must not take the mouse
  bar.onpointermove = (m) => {
    const [dx, dy] = [m.clientX - e.clientX, m.clientY - e.clientY];
    if (viewer.docked) {
      if (Math.abs(dx) + Math.abs(dy) < 6) return;  // a click, not a drag
      placeViewer(false);
      Object.assign(box.style, { width: `${from.width}px`, height: `${Math.min(from.height, innerHeight * 0.8)}px` });
    }
    box.style.left = `${Math.max(80 - box.offsetWidth, Math.min(innerWidth - 80, from.left + dx))}px`;
    box.style.top = `${Math.max(0, Math.min(innerHeight - 50, from.top + dy))}px`;
  };
  bar.onpointerup = bar.onpointercancel = () => { bar.onpointermove = null; box.classList.remove("moving"); };
};
$("#viewerGrip").onpointerdown = (e) => {
  const box = $("#viewer"), grip = e.currentTarget, from = box.getBoundingClientRect();
  e.preventDefault();
  grip.setPointerCapture(e.pointerId);
  box.classList.add("moving");
  grip.onpointermove = (m) => {
    box.style.width = `${from.width + m.clientX - e.clientX}px`;       // the limits are in the style sheet
    if (!viewer.docked) box.style.height = `${from.height + m.clientY - e.clientY}px`;
  };
  grip.onpointerup = grip.onpointercancel = () => { grip.onpointermove = null; box.classList.remove("moving"); };
};
$("#viewerDock").onclick = () => placeViewer(true);
new ResizeObserver(makeRoom).observe($("#viewer"));
addEventListener("resize", () => {
  const box = $("#viewer");
  if (box.open && !viewer.docked && (box.offsetLeft > innerWidth - 80 || box.offsetTop > innerHeight - 50)) placeViewer(true);
  makeRoom();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#viewer").open) closeViewer(); });
document.addEventListener("click", (e) => {
  if (e.target.matches("[data-view]")) openDoc(Number(e.target.dataset.view));
});
$("#viewerClose").onclick = closeViewer;

// (re)send one document; opts: {password, doc_type}
async function sendDoc(doc, opts = {}) {
  state.employers = state.employers.filter((e) => e.docId !== doc.id);
  state.receipts = state.receipts.filter((r) => r.docId !== doc.id);
  dropSupport(doc);
  Object.assign(doc, { status: "loading", doc_type: "", payslip: null, support: null, error: "", error_code: "", warnings: [], summary: "" });
  renderDocs();
  const body = new FormData();
  body.append("files", doc.file);
  if (opts.password) body.append("password", opts.password);
  if (opts.doc_type) body.append("doc_type", opts.doc_type);
  try {
    const res = await fetch("/api/documents", { method: "POST", body });
    if (!res.ok) throw new Error(`שגיאת שרת (${res.status}): ${(await res.text()).slice(0, 200)}`);
    const [item] = await res.json();
    if (item.error_code === "unknown_type" && !opts.doc_type && (doc.hint === "donation_receipt" || state.meta.support[doc.hint]))
      return sendDoc(doc, { ...opts, doc_type: doc.hint });
    const badges = { password_required: "מוגן בסיסמה", wrong_password: "מוגן בסיסמה",
                     ocr_unavailable: "קובץ סרוק", unreadable: "לא נקרא" };
    Object.assign(doc, { status: "done", doc_type: item.doc_type, doc_type_he: badges[item.error_code] || item.doc_type_he,
                         error: item.error, error_code: item.error_code, warnings: [] });
    if (opts.password && !item.error_code?.includes("password")) doc.password = opts.password;
    if (item.employer) {
      const e = item.employer;
      const fields = {};
      const found = {};
      for (const [k, v] of Object.entries(e.fields)) { fields[k] = v.value; found[k] = v.value; }
      state.employers.push({ id: nextId++, docId: doc.id, owner: "", ...e, fields, found });
      doc.warnings = e.warnings;
      if (!Object.keys(e.fields).length) {
        doc.warnings = ["לא נמצא אף סכום בטופס. אפשר להזין את הסכומים ידנית בשלב הבא, ולהכין דיווח אנונימי בלחיצה על \"דיווח על בעיה בזיהוי\"."];
      }
      prefillId(e.employee_id);
    } else if (item.receipts) {
      for (const r of item.receipts) {
        const known = r.institution_number && state.renamed[r.institution_number];
        state.receipts.push({ id: nextId++, docId: doc.id, ...r, read_name: r.institution_name, institution_name: known || state.renamed[r.institution_name] || r.institution_name, owner: "", include: true });
        // a file of many receipts says beside each warning which one it is about
        doc.warnings.push(...r.warnings.map((w) => (item.receipts.length > 1 ? `${pagesOf(r)}: ${w}` : w)));
      }
    } else if (item.payslip) {
      doc.payslip = { owner: "", ...item.payslip };
    } else if (item.id_appendix) {
      applyAppendix(doc, item.id_appendix);
    } else if (item.support) {
      const { warnings, ...support } = item.support;
      doc.support = { owner: "", applied: "", ...support };
      doc.warnings = warnings;
    }
  } catch (err) {
    const msg = err instanceof TypeError ? "אין חיבור לכלי. ודאו שהחלון הקטן שלו עדיין פתוח (או החלון של python -m webapp)." : String(err.message || err);
    Object.assign(doc, { status: "done", doc_type_he: "שגיאה", error: msg, error_code: "network" });
    console.error(err);
  }
  autoYear();
  fillNames();
  renderDocs();
  if (state.step > 1) refreshStep();
}

// The open step again, after a document that was uploaded in it has been read
function refreshStep() {
  const focused = document.activeElement?.name || document.activeElement?.dataset?.for;
  ({ 2: renderIncome, 3: renderDonations, 4: () => { renderChildren(); syncChecks(); renderBank(); }, 5: renderSummary })[state.step]?.();
  if (focused && !document.activeElement?.name) $(`#personalForm [name="${focused}"], .credits [name="${focused}"]`)?.focus();
}

function docActions(d) {
  const box = document.createElement("div");
  box.className = "doc-actions";
  if (d.error_code === "password_required" || d.error_code === "wrong_password") {
    box.innerHTML = `<input type="password" placeholder="סיסמת הקובץ" autocomplete="off" dir="ltr">
                     <button class="btn">פתיחה</button>`;
    const [inp, btn] = box.children;
    const go = () => inp.value && sendDoc(d, { password: inp.value });
    btn.onclick = go;
    inp.onkeydown = (e) => { if (e.key === "Enter") go(); };
  } else if (d.error_code === "unknown_type" || d.error_code === "unreadable" || d.doc_type === "payslip") {
    box.innerHTML = `<span class="small muted">זה בעצם:</span>
                     ${d.doc_type === "payslip" ? "" : '<button class="btn" data-t="payslip">תלוש שכר</button>'}
                     <button class="btn" data-t="form_106">טופס 106</button>
                     <button class="btn" data-t="donation_receipt">קבלה על תרומה</button>
                     <button class="btn" data-t="id_appendix">ספח ת"ז</button>`;
    box.querySelectorAll("button").forEach((b) => {
      b.onclick = () => sendDoc(d, { doc_type: b.dataset.t, password: d.password });
    });
    if (d.doc_type !== "payslip") box.append(supportTypeSelect(d));
  } else if (supportType(d)) {
    box.append(supportTypeSelect(d));
  } else {
    return null;
  }
  return box;
}

function prefillId(id) {
  const input = $("#personalForm [name=id_number]");
  if (id && !input.value) input.value = state.autoId = id;
}

// ---------- whose Form 106 is it ----------
const idValue = (sel) => { const v = $(sel).value.trim(); return validIsraeliId(v) ? v.padStart(9, "0") : ""; };
const filerId = () => idValue("#personalForm [name=id_number]");
const filerIdIsGuess = () => state.autoId !== "" && filerId() === state.autoId;
// Some forms print 8 digits only: no leading digit, or no check digit
const sameId = (printed, id) => id !== "" && (printed.padStart(9, "0") === id || (printed.length === 8 && (id.startsWith(printed) || id.endsWith(printed))));

// Nobody to confuse the filer with, once the marital status says so
const ownerByStatus = () => ($("#personalForm").elements.marital_status.value && !isMarried() ? { owner: "filer", by: "single" } : { owner: "", by: "" });

// {owner: "filer" | "spouse" | "" (unknown), by: "user" | "id" | "single" | ""}
function ownerOf(emp) {
  if (emp.owner) return { owner: emp.owner, by: "user" };
  // an ID that came from a 106 says nothing about which spouse is the filer
  const ids = { filer: filerIdIsGuess() ? "" : filerId(), spouse: idValue("#spouseForm [name=spouse_id_number]") };
  for (const printed of [emp.employee_id ? [emp.employee_id] : [], emp.id_hints || []]) {
    const match = Object.keys(ids).filter((who) => printed.some((p) => sameId(p, ids[who])));
    if (match.length === 1) return { owner: match[0], by: "id" };
  }
  return ownerByStatus();
}

// ---------- whose donation receipt is it ----------
const nameTokens = (s) => String(s || "").replace(/['"׳״`]/g, "").split(/[^\p{L}]+/u).filter(Boolean);
const FILLERS = ["ו", "מר", "גב", "גברת"];

// A first name next to its last name, with only the other spouse's names in between:
// "ישראל ושרה ישראלי" names both. A last name alone names nobody.
function namedIn(lines, person, others) {
  const is = (word, names) => names.includes(word) || (/^[ולמ]/.test(word) && word.length > 2 && names.includes(word.slice(1)));
  const between = [...FILLERS, ...others.first, ...others.last, ...person.first];
  return lines.some((line) => {
    const words = nameTokens(line);
    return words.some((word, i) => is(word, person.first) && [1, -1].some((step) => {
      let j = i + step;
      while (words[j] && !is(words[j], person.last) && is(words[j], between)) j += step;
      return words[j] !== undefined && is(words[j], person.last);
    }));
  });
}

// Which of the couple the receipt names
function receiptNames(r) {
  const [mine, theirs] = [$("#personalForm").elements, $("#spouseForm").elements];
  const person = (first, last) => ({ first: nameTokens(first).filter((t) => t.length > 1), last: nameTokens(last).filter((t) => t.length > 1) });
  const filer = person(mine.first_name.value, mine.last_name.value);
  const spouse = person(theirs.spouse_first_name.value, theirs.spouse_last_name.value || mine.last_name.value);
  const lines = r.name_lines || [];
  const has = (id) => (r.id_hints || []).some((p) => sameId(p, id));
  const isFiler = namedIn(lines, filer, spouse) || (!filerIdIsGuess() && has(filerId()));
  const isSpouse = namedIn(lines, spouse, filer) || has(idValue("#spouseForm [name=spouse_id_number]"));
  return { filer: isFiler, spouse: isSpouse };
}

// A receipt that names only one of them is theirs. The user chooses when it names both, or when no name was found.
// by: "user" | "both" | "name" | "single" | ""
function receiptOwner(r) {
  const named = receiptNames(r);
  if (named.filer !== named.spouse) return { owner: named.filer ? "filer" : "spouse", by: "name" };
  if (r.owner) return { owner: r.owner, by: "user" };
  if (named.filer) return { owner: "filer", by: "both" };
  return ownerByStatus();
}

// How documents call each of the couple: by first name, once it is filled
const firstName = { filer: () => $("#personalForm [name=first_name]").value.trim(), spouse: () => $("#spouseForm [name=spouse_first_name]").value.trim() };
const donorLabel = (who) => firstName[who]() || { filer: "שלי", spouse: "של בן/בת הזוג" }[who];

function receiptCounts(r) {
  const year = String(r.date || "").split(/[./-]/)[2];
  return r.include && r.amount > 0 && (!year || Number(year.length === 2 ? `20${year}` : year) === state.year);
}
// Different files that look like the same receipt, such as a scan and the original
function repeatedReceipts() {
  const seen = new Set();
  return state.receipts.filter((r) => {
    if (!receiptCounts(r) || !r.date) return false;
    const key = `${r.date}|${r.amount}|${r.institution_number || ""}`;
    if (seen.has(key)) return true;
    seen.add(key);
    return false;
  });
}
const unownedReceipts = () => state.receipts.filter((r) => receiptCounts(r) && !receiptOwner(r).owner);

// ---------- the people named on the forms ----------
// {id, first, last, docs} for every valid ID on a Form 106 or a payslip
function peopleOnForms() {
  const people = new Map();
  for (const e of [...state.employers, ...state.docs.flatMap((d) => d.payslip || [])]) {
    if (!e.employee_id) continue;
    const p = people.get(e.employee_id) || { id: e.employee_id, first: "", last: "", docs: 0 };
    p.docs += 1;
    p.first ||= e.employee_first_name || "";
    p.last ||= e.employee_last_name || "";
    people.set(p.id, p);
  }
  return [...people.values()];
}
const confirmedIds = () => ({ filer: filerIdIsGuess() ? "" : filerId(), spouse: idValue("#spouseForm [name=spouse_id_number]") });
const unplacedPeople = () => peopleOnForms().filter((p) => !Object.values(confirmedIds()).includes(p.id));

// A form's printed name is surer than one read from a picture, so it may replace that, but never what the user typed
function fillNames() {
  const ids = confirmedIds();
  for (const p of peopleOnForms())
    for (const [who, form, prefix] of [["filer", "#personalForm", ""], ["spouse", "#spouseForm", "spouse_"]]) {
      if (ids[who] !== p.id) continue;
      for (const [key, value] of [["first_name", p.first], ["last_name", p.last]]) {
        const input = $(form).elements[prefix + key];
        if (value && (!input.value || input.value === input.dataset.auto)) input.value = input.dataset.auto = value;
      }
    }
  renderCouple();
}

function placePerson(person, who) {
  const others = unplacedPeople().filter((p) => p.id !== person.id);
  const put = (p, side) => { $(side === "filer" ? "#personalForm [name=id_number]" : "#spouseForm [name=spouse_id_number]").value = p.id; };
  if (filerIdIsGuess()) $("#personalForm [name=id_number]").value = "";
  state.autoId = "";
  put(person, who);
  const otherSide = who === "filer" ? "spouse" : "filer";
  if (others.length === 1 && !confirmedIds()[otherSide]) put(others[0], otherSide);
  fillNames();
  renderDocs();
}

// Asked once for all the forms, instead of on each of them
function peopleCard() {
  const people = unplacedPeople();
  if (!people.length || ownerByStatus().by === "single") return "";
  const card = document.createElement("section");
  card.className = "doc-group people";
  card.innerHTML = `<h3>${people.length > 1 ? "מי בן הזוג הרשום (מגיש הבקשה)?" : "מי זה?"}</h3>
    <p class="muted small empty">האנשים האלה מופיעים בטפסים. בחירה אחת תשייך את כל המסמכים שלהם. בן הזוג הרשום הוא מגיש הבקשה, ו"בן/בת הזוג" הוא בן הזוג השני.</p>`;
  const open = confirmedIds();
  for (const p of people) {
    const row = document.createElement("div");
    row.className = "person";
    row.innerHTML = `<div><b>${esc(`${p.first} ${p.last}`.trim() || "שם לא נקרא")}</b>
      <span class="muted small">מספר זהות שמסתיים ב-${p.id.slice(-4)} · ${p.docs === 1 ? "מסמך אחד" : `${p.docs} מסמכים`}</span></div>`;
    for (const [who, text] of [["filer", "בן הזוג הרשום"], ["spouse", "בן/בת הזוג"]]) {
      if (open[who]) continue;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn";
      b.textContent = text;
      b.onclick = () => placePerson(p, who);
      row.append(b);
    }
    if (open.filer && open.spouse)
      row.insertAdjacentHTML("beforeend", `<span class="small">המספר לא תואם לאף אחד מכם. בדקו את מספרי הזהות בשלב "פרטים אישיים".</span>`);
    card.append(row);
  }
  return card;
}

function chooseOwner(emp, owner) {
  setOwner(emp, owner);
  fillNames();
}

function setOwner(emp, owner) {
  emp.owner = owner;
  if (!owner || !emp.employee_id) return;
  const mine = $("#personalForm [name=id_number]");
  const theirs = $("#spouseForm [name=spouse_id_number]");
  if (owner === "filer") {
    if (!mine.value || filerIdIsGuess()) { mine.value = emp.employee_id; state.autoId = ""; }
  } else {
    if (filerIdIsGuess() && state.autoId === emp.employee_id) mine.value = state.autoId = "";
    if (!theirs.value) theirs.value = emp.employee_id;
  }
}

const hasAmounts = (e) => Object.values(e.fields).some(Boolean);
const unownedEmployers = () => state.employers.filter((e) => inYear(e) && hasAmounts(e) && !ownerOf(e).owner);

// What stops the amounts from reaching the right spouse's column
function ownerErrors() {
  const errors = unownedEmployers().map((e) =>
    `בשלב "הכנסות" צריך לבחור של מי ${e.source_file ? `הטופס ${e.source_file}` : `המעסיק ${e.employer_name || "שהוזן ידנית"}`}`);
  errors.push(...unownedReceipts().map((r) => `בשלב "תרומות" צריך לבחור על שם מי הקבלה ${r.source_file || "שהוזנה ידנית"}`));
  const spouse = state.employers.some((e) => inYear(e) && hasAmounts(e) && ownerOf(e).owner === "spouse") || spouseAmounts().length
    || state.receipts.some((r) => receiptCounts(r) && receiptOwner(r).owner === "spouse");
  if (spouse && !isMarried()) errors.push("הוזנו סכומים של בן/בת הזוג, אבל המצב המשפחתי אינו נשוי/אה");
  return errors;
}

// Fill empty fields only: what the user typed always wins
function prefill(form, values, prefix = "") {
  let count = 0;
  for (const [key, value] of Object.entries(values)) {
    const input = form.elements[prefix + key];
    if (value && input && !input.value) { input.value = input.dataset.auto = value; count++; }
  }
  return count;
}

function applyAppendix(doc, a) {
  const form = $("#personalForm");
  const spouseForm = $("#spouseForm");
  const id = a.personal.id_number;
  const replaced = id && filerIdIsGuess() && id !== state.autoId;
  if (id && filerIdIsGuess()) form.elements.id_number.value = state.autoId = "";
  const mine = form.elements.id_number.value.trim().padStart(9, "0");
  const known = form.elements.id_number.value.trim() !== "";
  doc.warnings = [...a.warnings];
  if (replaced) doc.warnings.push("מי שהספח על שמו נרשם כמגיש הבקשה (בן הזוג הרשום). אם זה בן/בת הזוג, לחצו על \"החלפה ביניכם\" בראש הדף.");
  let filled;
  if (id && known && id !== mine) {
    // someone else's appendix: use it only when it is clearly the spouse's
    if (a.spouse.id_number !== mine && spouseForm.elements.spouse_id_number.value.trim() !== id) {
      doc.warnings.push("מספר הזהות בספח שונה מזה שכבר מולא בפרטים האישיים, ולכן לא מולאו ממנו פרטים. אם המספר שמולא שגוי, תקנו אותו והעלו את הספח שוב.");
      doc.summary = "לא מולאו פרטים";
      return;
    }
    filled = prefill(spouseForm, a.personal, "spouse_") + prefill(form, a.spouse);
    if (a.personal.marital_status) filled += prefill(form, { marital_status: a.personal.marital_status });
  } else {
    filled = prefill(form, a.personal) + prefill(spouseForm, a.spouse, "spouse_");
  }
  // the two parents' appendices list the same children
  state.children = state.children.filter((c) => c.docId !== doc.id);
  const have = state.children.map((c) => c.birth_date);
  for (const date of a.children) {
    const i = have.indexOf(date);
    if (i >= 0) have.splice(i, 1);
    else state.children.push({ id: nextId++, docId: doc.id, birth_date: date, place: "" });
  }
  doc.summary = `מולאו ${filled} פרטים אישיים · ${a.children.length ? `ילדים: ${a.children.length}` : "לא נמצאו ילדים"}`;
  if (a.personal.marital_status) doc.warnings.push("הספח מראה את המצב המשפחתי ביום ההנפקה. בדקו שזה היה המצב גם בסוף שנת המס.");
  if (a.children.length) doc.warnings.push('בשלב "פרטים אישיים" צריך לבחור לכל ילד איפה הוא נספר.');
  $("#spouseSection").hidden = !isMarried();
  syncChildren();
  syncChecks();
  fillNames();
}

// ---------- supporting documents ----------
// Their details go to the same fields the user can fill by hand, and only to empty ones.
const DETAILS_HE = { bank_name: "בנק", bank_branch: "סניף", bank_account: "חשבון", locality: "יישוב", locality_from: "מתאריך", locality_to: "עד תאריך",
  discharge_month: "חודש השחרור", discharge_year: "שנת השחרור", service_months: "חודשי שירות", study_year: "שנת סיום הלימודים",
  study_degree: "סוג התואר", study_code: "קוד", btl_year: "שנה", btl_income: "סכום לפני מס", btl_tax: "מס שנוכה", security_income: "הכנסה", security_months: "חודשים", aliyah_date: "תאריך העלייה", return_date: "תאריך החזרה" };
const supportType = (d) => state.meta.support[d.doc_type];
const supportOwner = (d) => (supportType(d)?.personal ? ownerOf(d.support).owner : "filer");

function detailField(key, owner) {
  const input = $("#bankForm").elements[key];
  if (input) return { get: () => input.value.trim(), set: (v) => { input.value = v; } };
  const name = (owner === "spouse" ? "spouse_" : "") + key;
  return { get: () => state.credits[name] || "", set: (v) => { if (v) state.credits[name] = v; else delete state.credits[name]; } };
}

const ownDetails = (d) => Object.entries(d.support.details).filter(([key]) => !key.startsWith("btl_"));

// National Insurance payments: one person may have several confirmations, so they are added up.
// A sum the user typed or corrected is never replaced.
const BTL_CODES = ["194", "196", "040"];
const btlCounts = (d) => d.support?.details.btl_income && d.doc_type === "btl" && supportOwner(d) && (supportOwner(d) === "filer" || isMarried())
  && (!d.support.details.btl_year || Number(d.support.details.btl_year) === state.year);
function btlTotals() {
  const totals = Object.fromEntries(BTL_CODES.map((c) => [c, 0]));
  for (const d of state.docs.filter(btlCounts)) {
    totals[supportOwner(d) === "spouse" ? "196" : "194"] += Number(d.support.details.btl_income);
    totals["040"] += Number(d.support.details.btl_tax || 0);
  }
  return totals;
}
const justFilled = new Set();     // their group opens, so that the user sees what was filled
function syncBtl() {
  for (const [code, total] of Object.entries(btlTotals())) {
    if ((state.amounts[code] || 0) === (state.autoAmounts[code] || 0) && (state.amounts[code] || 0) !== total) {
      state.amounts[code] = total || null;
      if (total) justFilled.add(code);
    }
    state.autoAmounts[code] = total;
  }
}
function btlNote(d) {
  const { btl_year, btl_income } = d.support.details;
  if (!btl_income) return "";
  if (btl_year && Number(btl_year) !== state.year) return ` · לא נכלל בבקשה לשנת ${state.year}`;
  if (!btlCounts(d)) return "";
  const totals = btlTotals(), codes = [supportOwner(d) === "spouse" ? "196" : "194", "040"];
  return codes.some((c) => totals[c] && (state.amounts[c] || 0) !== totals[c]) ? ' · תחת "סכומים נוספים" רשום סכום אחר. כדאי לבדוק' : ' · נרשם תחת "סכומים נוספים"';
}

function dropSupport(d) {
  if (!d?.support?.applied) return;
  for (const [key, value] of ownDetails(d)) {
    const field = detailField(key, d.support.applied);
    if (field.get() === value) field.set("");      // what the user corrected stays
  }
  d.support.applied = "";
}

function syncSupport() {
  for (const d of state.docs) {
    if (!d.support) continue;
    const owner = supportOwner(d);
    if (owner === d.support.applied) continue;
    dropSupport(d);
    d.support.applied = owner;
    if (!owner) continue;
    const fields = ownDetails(d).map(([key, value]) => [detailField(key, owner), value]);
    // two documents of the same kind: the details of one are not mixed with the other's
    if (fields.every(([field, value]) => !field.get() || field.get() === value)) for (const [field, value] of fields) field.set(value);
  }
  syncBtl();
}

const showDetail = (key, value) => (/^\d{4}-\d\d-\d\d$/.test(value) ? value.split("-").reverse().join("/")
  : key === "study_degree" ? state.meta.credits.rows.flatMap((r) => (r.keys.includes(key) ? r.options : [])).find((o) => o.value === value)?.he || value
  : ["security_income", "btl_income", "btl_tax"].includes(key) ? fmt(Number(value)) : value);

function supportSummary(d) {
  const parts = Object.entries(d.support.details).map(([key, value]) => `${DETAILS_HE[key]}: ${showDetail(key, value)}`);
  const other = d.support.applied && ownDetails(d).some(([key, value]) => detailField(key, d.support.applied).get() !== value);
  return parts.join(" · ") + btlNote(d) + (other ? " · בטופס רשומים פרטים אחרים, ולכן אלה לא הועתקו לשם" : "");
}

function supportTypeSelect(d) {
  const select = document.createElement("select");
  select.setAttribute("aria-label", `סוג המסמך ${d.name}`);
  select.innerHTML = `<option value="">${supportType(d) ? "לשינוי סוג המסמך" : "אישור או מסמך אחר"}</option>${Object.entries(state.meta.support).filter(([k]) => k !== d.doc_type).map(([k, t]) => `<option value="${k}">${esc(t.he)}</option>`).join("")}`;
  select.onchange = () => { if (select.value) sendDoc(d, { doc_type: select.value, password: d.password }); };
  return select;
}

// Upload areas inside the steps; each shows only the documents that belong there
const AMOUNT_DOCS = ["btl", "withholding", "severance", "insurance"];
const AREAS = {
  donation_receipt: (d) => d.hint === "donation_receipt" && (d.status === "loading" || d.error || d.doc_type !== "donation_receipt"),   // the others are in the table
  personal: (d) => d.doc_type === "id_appendix" || d.hint === "personal",      // shown where it was uploaded, whatever it is
  bank_proof: (d) => d.hint !== "personal" && d.doc_type === "bank_proof" || (d.hint === "bank_proof" && !supportType(d)),
  amounts: (d) => AMOUNT_DOCS.includes(d.doc_type) || (d.hint === "amounts" && (d.status === "loading" || d.error || (supportType(d) && d.doc_type !== "bank_proof"))),
  support: (d) => (d.hint !== "personal" && supportType(d) && d.doc_type !== "bank_proof" && !AMOUNT_DOCS.includes(d.doc_type)) || (d.hint === "support" && (d.status === "loading" || d.error)),
  summary: (d) => d.hint === "summary" && (d.status === "loading" || d.error),
};

for (const area of $$(".drop-area")) {
  area.innerHTML = `<label class="dropzone small-zone"><input type="file" multiple accept=".pdf,.jpg,.jpeg,.png" hidden><span>⬆ ${esc(area.dataset.text)}</span><span class="muted small">גרירה לכאן או לחיצה לבחירה</span></label><div data-docs></div>`;
  const zone = $("label", area), input = $("input", area);
  input.onchange = () => { upload([...input.files], area.dataset.area); input.value = ""; };
  zone.ondragover = (e) => { e.preventDefault(); zone.classList.add("over"); };
  zone.ondragleave = () => zone.classList.remove("over");
  zone.ondrop = (e) => { e.preventDefault(); zone.classList.remove("over"); upload([...e.dataTransfer.files], area.dataset.area); };
}

function renderAreas() {
  for (const area of $$(".drop-area")) {
    const docs = state.docs.filter(AREAS[area.dataset.area]);
    $("[data-docs]", area).replaceChildren(docs.length ? docItems(docs) : "");
  }
}

function removeDoc(id) {
  dropSupport(state.docs.find((d) => d.id === id));
  state.children = state.children.filter((c) => c.docId !== id);
  syncChildren();
  state.docs = state.docs.filter((d) => d.id !== id);
  state.employers = state.employers.filter((e) => e.docId !== id);
  state.receipts = state.receipts.filter((r) => r.docId !== id);
  autoYear();
  renderDocs();
  if (state.step > 1) refreshStep();
}

const pagesOf = (r) => (r.pages?.length > 1 ? `עמודים ${r.pages[0]}–${r.pages.at(-1)}` : r.pages?.length ? `עמוד ${r.pages[0]}` : "");
const receiptSummary = (r) => [r.institution_name ? `תרומה ל${r.institution_name}` : "שם המוסד לא זוהה", r.amount ? `סכום ${fmt(r.amount)}` : "", r.date].filter(Boolean).join(" · ");

// Built when shown, so a name the user corrects later appears here too
function docSummary(d) {
  const own = state.receipts.filter((x) => x.docId === d.id);
  if (own.length > 1) return `${own.length} קבלות בקובץ, סך הכול ${fmt(own.reduce((sum, r) => sum + (r.amount || 0), 0))}`;
  if (own.length) return receiptSummary(own[0]);
  const e = state.employers.find((x) => x.docId === d.id);
  if (e) return `${e.employer_name || "שם המעסיק לא זוהה"} · שנת ${e.tax_year ?? "לא זוהתה"} · פורמט ${e.issuer_he}`;
  if (d.payslip) return `${d.payslip.employer_name || "שם המעסיק לא זוהה"}${d.payslip.tax_year ? ` · שנת ${d.payslip.tax_year}` : ""}`;
  if (d.support) return supportSummary(d);
  return d.summary;
}

const receiptOwnerNote = (r) => {
  const { owner, by } = receiptOwner(r);
  return by === "both" ? ` · על שם שניכם, נרשמת אצל ${firstName.filer() || "בן הזוג הרשום"}`
    : owner ? ` · ${donorLabel(owner)}` : " · עוד לא ידוע על שם מי הקבלה";
};

function docOwner(d) {
  const own = state.receipts.filter((r) => r.docId === d.id);
  if (own.length) return own.length === 1 ? receiptOwnerNote(own[0]) : "";
  const emp = state.employers.find((e) => e.docId === d.id) || (supportType(d)?.personal && d.support);
  if (!emp) return "";
  const { owner } = ownerOf(emp);
  return owner ? ` · ${donorLabel(owner)}` : " · עוד לא ידוע של מי הטופס";
}

// Areas of the documents step. "empty" is shown when the area has no document;
// an area without it appears only when needed.
const DOC_GROUPS = [
  { title: "בקריאה", has: (d) => d.status === "loading" },
  { title: "טופסי 106", type: "form_106", empty: "עוד לא הועלה טופס 106." },
  { title: "תלושי שכר", type: "payslip" },
  { title: "קבלות על תרומות", type: "donation_receipt", empty: "עוד לא הועלו קבלות." },
  { title: "ספח תעודת זהות", type: "id_appendix", empty: "עוד לא הועלה ספח." },
  { title: "אישורים ומסמכים נלווים", has: (d) => d.status === "done" && supportType(d), empty: "עוד לא הועלו אישורים." },
];
const groupOf = (d) => DOC_GROUPS.find((g) => (g.has ? g.has(d) : d.status === "done" && d.doc_type === g.type));

function renderDocs() {
  syncSupport();
  renderAreas();
  const box = $("#docList");
  $("#noDocsHint").hidden = state.docs.length > 0;
  box.innerHTML = "";
  if (!state.docs.length) return;
  box.append(peopleCard());
  const other = { title: "מסמכים אחרים וקבצים שלא נקראו" };
  for (const g of [...DOC_GROUPS, other]) {
    const docs = state.docs.filter((d) => (groupOf(d) || other) === g);
    if (!docs.length && !g.empty) continue;
    const area = document.createElement("section");
    area.className = "doc-group";
    area.innerHTML = `<h3>${g.title} <span class="count">(${docs.length})</span></h3>`;
    const split = g.type === "form_106" || g.type === "payslip";
    if (split && (isMarried() || docs.some((d) => docOwnerKey(d) === "spouse"))) area.append(...ownerAreas(g, docs));
    else if (docs.length) area.append(docItems(docs));
    else area.insertAdjacentHTML("beforeend", `<p class="muted small empty">${g.empty}</p>`);
    box.append(area);
  }
}

// Whose Form 106 or payslip a document is; undefined for the other kinds
const ownedPart = (d) => d.payslip || (supportType(d)?.personal && d.support) || state.employers.find((e) => e.docId === d.id);
const docOwnerKey = (d) => (ownedPart(d) ? ownerOf(ownedPart(d)).owner : d.doc_type === "form_106" || d.doc_type === "payslip" ? "" : undefined);

// One area for each spouse, and one for documents still waiting for a choice
function ownerAreas(group, docs) {
  const title = (who, role) => (firstName[who]() ? `${esc(firstName[who]())} <span class="count">${role}</span>` : donorLabel(who));
  return [["filer", title("filer", "בן הזוג הרשום")], ["spouse", title("spouse", "בן/בת הזוג")],
          ["", "עוד לא ידוע של מי. צריך לבחור"]].map(([key, title]) => {
    const own = docs.filter((d) => docOwnerKey(d) === key);
    if (!own.length && !key) return "";
    const area = document.createElement("div");
    area.className = "doc-owner" + (key ? "" : " unknown");
    area.innerHTML = `<h4>${title} <span class="count">(${own.length})</span></h4>`;
    if (own.length) area.append(docItems(own));
    else area.insertAdjacentHTML("beforeend", `<p class="muted small empty">${group.empty || "אין תלושים."}</p>`);
    return area;
  });
}

// The receipts of a file that holds several
function receiptList(d) {
  const own = state.receipts.filter((r) => r.docId === d.id);
  return own.length < 2 ? "" : `<ul class="small receipt-list">${own.map((r) => `<li>${esc(`${pagesOf(r)}: ${receiptSummary(r)}${receiptOwnerNote(r)}`)}</li>`).join("")}</ul>`;
}

function docItems(docs) {
  const ul = document.createElement("ul");
  ul.className = "doclist";
  // each spouse's documents together, the undecided ones last
  const rank = (d) => { const e = [...state.employers, ...state.receipts].find((x) => x.docId === d.id); return e ? ["filer", "spouse", ""].indexOf((e.fields ? ownerOf(e) : receiptOwner(e)).owner) : 0; };
  for (const d of [...docs].sort((a, b) => rank(a) - rank(b))) {
    const li = document.createElement("li");
    let badge;
    if (d.status === "loading") badge = `<span class="spinner"></span>`;
    else if (d.error) badge = `<span class="badge err">${esc(d.doc_type_he)}</span>`;
    else if (d.warnings?.length) badge = `<span class="badge warn">${esc(d.doc_type_he)}</span>`;
    else badge = `<span class="badge ok">${esc(d.doc_type_he)}</span>`;
    li.innerHTML = `
      <div class="info">
        <div>${file(d.name)} &nbsp; ${badge}${viewButton(d.id)}${d.file && d.status === "done" && !d.error_code?.includes("password") ? ` <button type="button" class="view-btn" data-report="${d.id}">דיווח על בעיה בזיהוי</button>` : ""}</div>
        ${docSummary(d) ? `<div class="muted small doc-summary">${esc(docSummary(d) + docOwner(d))}</div>` : ""}
        ${receiptList(d)}
        ${d.error ? `<div class="small" style="color:var(--err)">${esc(d.error)}</div>` : ""}
        ${d.warnings?.length ? `<ul class="warnings">${d.warnings.map((w) => `<li>⚠️ ${esc(w)}</li>`).join("")}</ul>` : ""}
      </div>`;
    if (d.payslip) {
      const name = document.createElement("input");
      name.className = "doc-name";
      name.placeholder = "שם המעסיק";
      name.setAttribute("aria-label", `שם המעסיק בתלוש ${d.name}`);
      name.value = d.payslip.employer_name;
      name.onchange = () => { d.payslip.employer_name = name.value.trim(); renderDocs(); };
      li.querySelector(".info").appendChild(name);
    }
    if (ownedPart(d) && ownerByStatus().by !== "single") {
      const owner = document.createElement("select");
      owner.setAttribute("aria-label", `של מי המסמך ${d.name}`);
      owner.innerHTML = `<option value="">של מי המסמך?</option><option value="filer">${esc(donorLabel("filer"))}</option><option value="spouse">${esc(donorLabel("spouse"))}</option>`;
      owner.value = docOwnerKey(d);
      owner.onchange = () => { chooseOwner(ownedPart(d), owner.value); renderDocs(); if (state.step > 1) refreshStep(); };
      li.querySelector(".info").appendChild(owner);
    }
    const actions = d.status === "done" ? docActions(d) : null;
    if (actions) li.querySelector(".info").appendChild(actions);
    const del = document.createElement("button");
    del.className = "icon-btn";
    del.title = "הסרה";
    del.textContent = "✕";
    del.onclick = () => removeDoc(d.id);
    li.appendChild(del);
    ul.appendChild(li);
  }
  return ul;
}

// ---------- 2. income ----------
function autoYear() {
  if (state.yearTouched) return;
  const counts = {};
  for (const e of state.employers) if (e.tax_year) counts[e.tax_year] = (counts[e.tax_year] || 0) + 1;
  const years = state.meta.years.map((y) => y.year);
  const best = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([y]) => Number(y)).find((y) => years.includes(y));
  state.year = best ?? state.year ?? years[years.length - 1];
  syncChildren();
}

// How long is left to file for the chosen year, and for the oldest year when its last day is near
const SOON_DAYS = 90;
function daysLeft(info) {
  const [y, m, d] = info.last_day.split("-").map(Number), now = new Date();
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 864e5);
}
function deadlineText(info) {
  const days = daysLeft(info), last = info.last_day.split("-").map(Number).reverse().join(".");
  const left = days === 0 ? "היום הוא היום האחרון" : days === 1 ? "נשאר יום אחד" : days <= SOON_DAYS ? `נשארו ${days} ימים` : "";
  return `אפשר להגיש בקשה על שנת ${info.year} עד ${last}${left && `. ${left}`}.`;
}
function renderDeadline(info) {
  const open = state.meta.years.filter((y) => y.fileable && daysLeft(y) >= 0);
  const lines = open.filter((y) => y === info || (y === open[0] && daysLeft(y) <= SOON_DAYS));
  const box = $("#deadline");
  box.hidden = !lines.length;
  box.className = `alert ${lines.some((y) => daysLeft(y) <= SOON_DAYS) ? "warn" : "info"}`;
  box.innerHTML = lines.map((y) => `<div>${esc(deadlineText(y))}</div>`).join("");
}

function renderYear() {
  const sel = $("#yearSelect");
  sel.innerHTML = state.meta.years.map((y) => `<option value="${y.year}" ${y.year === state.year ? "selected" : ""}>${y.year}${y.fileable ? "" : " (לבדיקה בלבד)"}</option>`).join("");
  const info = state.meta.years.find((y) => y.year === state.year);
  renderDeadline(info);
  const win = $("#windowWarning");
  win.hidden = !info || info.fileable;
  win.textContent = `שימו לב: חלפו יותר מ-6 שנים מסוף שנת ${state.year}, ולכן כבר לא ניתן לבקש עליה החזר. אפשר להשתמש בה לבדיקה בלבד.`;
  const warn = $("#yearWarning");
  warn.hidden = !info || info.verified;
  warn.textContent = `הסכום המינימלי לתרומות בשנת ${state.year} לא נבדק מול הטופס הרשמי. הוא משפיע רק על ההערות בשלב "תרומות", ולא על החישוב של הסימולטור.`;
  const others = state.employers.filter((e) => e.tax_year && e.tax_year !== state.year);
  const box = $("#otherYears");
  box.hidden = !others.length;
  box.innerHTML = `טפסים משנה אחרת לא ייכללו בטופס הזה (כל שנה מוגשת בנפרד): ${others.map((e) => `${file(e.source_file)} (${e.tax_year})`).join(", ")}`;
}
$("#yearSelect").addEventListener("change", (e) => {
  state.year = Number(e.target.value);
  state.yearTouched = true;
  syncChildren();
  renderIncome();
});

function inYear(e) { return !e.tax_year || e.tax_year === state.year; }

function renderIncome() {
  renderYear();
  const wrap = $("#employers");
  wrap.innerHTML = "";
  if (!state.employers.length) addEmployer(false);
  for (const emp of state.employers) {
    const card = document.createElement("div");
    card.className = "employer" + (inYear(emp) ? "" : " excluded");
    const meta = emp.source_file
      ? `${file(emp.source_file)}${viewButton(emp.docId)} · תיק ניכויים ${esc(emp.employer_tax_file || "לא זוהה")} · פורמט ${esc(emp.issuer_he)}`
      : "הזנה ידנית";
    card.innerHTML = `<header><div style="flex:1"><div class="name-slot"></div><div class="meta">${meta}</div></div></header><div class="grid"></div>`;
    const name = document.createElement("input");
    name.className = "name-input";
    name.placeholder = "שם המעסיק";
    name.value = emp.employer_name || "";
    name.oninput = () => (emp.employer_name = name.value);
    $(".name-slot", card).appendChild(name);
    const owner = document.createElement("select");
    owner.setAttribute("aria-label", "של מי המעסיק");
    owner.style.width = "auto";
    owner.innerHTML = `<option value="">של מי הטופס?</option>${["filer", "spouse"].map((w) => `<option value="${w}">${firstName[w]() ? `המעסיק של ${esc(firstName[w]())}` : w === "filer" ? "המעסיק שלי" : "המעסיק של בן/בת הזוג"}</option>`).join("")}`;
    const who = ownerOf(emp);
    owner.value = who.owner;
    owner.classList.toggle("invalid", !who.owner && hasAmounts(emp));
    owner.onchange = () => { chooseOwner(emp, owner.value); renderIncome(); };
    $("header", card).appendChild(owner);
    const why = who.by === "id" ? "✓ השיוך זוהה לפי מספר הזהות שבטופס"
      : !who.owner && hasAmounts(emp) ? "לא ידוע של מי הטופס. צריך לבחור, או למלא את מספרי הזהות של שני בני הזוג." : "";
    if (why) $(".meta", card).insertAdjacentHTML("beforeend", `<div class="owner-note">${why}</div>`);
    if (!emp.docId) {
      const del = document.createElement("button");
      del.className = "icon-btn";
      del.textContent = "✕";
      del.title = "הסרת מעסיק";
      del.onclick = () => { state.employers = state.employers.filter((x) => x !== emp); renderIncome(); };
      $("header", card).appendChild(del);
    }
    const grid = $(".grid", card);
    for (const f of state.meta.fields.filter(inFormYear)) {
      const label = document.createElement("label");
      label.innerHTML = `<span>${esc(f.he)} <span class="hint">(קוד ${f.codes.join("/")})</span></span>`;
      label.appendChild(moneyInput(emp.fields[f.key] ?? null, (v) => { emp.fields[f.key] = v; renderIncomeTotals(); }));
      const hint = document.createElement("span");
      if (emp.found?.[f.key] !== undefined) {
        hint.className = "hint found";
        hint.textContent = `✓ נמצא בטופס: ${showNum(emp.found[f.key])}`;
      } else {
        hint.className = "hint";
        hint.textContent = emp.docId ? "לא נמצא בטופס" : "";
      }
      label.appendChild(hint);
      grid.appendChild(label);
    }
    wrap.appendChild(card);
  }
  renderAmounts();
  renderIncomeTotals();
}

// ---------- extra amounts ----------
const inFormYear = (r) => state.year >= (r.from ?? 0) && state.year <= (r.until ?? 9999);   // the form of that year has it
const amountRows = () => state.meta.amounts.flatMap((g) => g.rows)
  .filter(inFormYear);
const spouseAmounts = () => amountRows().filter((r) => state.amounts[r.codes[1]]).map((r) => r.codes[1]);

function renderAmounts() {
  syncBtl();           // the year or the marital status may have changed
  const box = $("#amounts");
  const open = $$("details", box).map((d) => d.open);
  box.innerHTML = "";
  state.meta.amounts.forEach((g, n) => {
    const rows = g.rows.filter((r) => amountRows().includes(r));
    const details = document.createElement("details");
    details.className = "amount-group";
    details.open = rows.some((r) => r.codes.some((c) => justFilled.has(c))) || (open[n] ?? rows.some((r) => r.codes.some((c) => state.amounts[c])));
    details.innerHTML = `<summary>${esc(g.title)}</summary><table class="table credits"><thead><tr><th></th><th>אני</th><th>בן/בת הזוג</th></tr></thead><tbody></tbody></table>`;
    for (const r of rows) {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${esc(r.he)}${r.hint ? `<small class="hint">${esc(r.hint)}</small>` : ""}</td>`;
      r.codes.forEach((code) => {
        const td = document.createElement("td");
        if (r.codes.length === 1) td.colSpan = 2;
        const input = moneyInput(state.amounts[code] ?? null, (v) => { state.amounts[code] = v; renderIncomeTotals(); });
        input.setAttribute("aria-label", `${r.he} ${code}`);
        input.name = `amount_${code}`;
        td.append(input);
        td.insertAdjacentHTML("beforeend", ` <bdi class="code">${code}</bdi>`);
        tr.append(td);
      });
      $("tbody", details).append(tr);
    }
    box.append(details);
  });
  justFilled.clear();
}

function addEmployer(render = true) {
  state.employers.push({ id: nextId++, docId: null, owner: "", source_file: "", employer_name: "", employer_tax_file: "",
                         tax_year: null, issuer_he: "", fields: {}, found: {}, warnings: [] });
  if (render) renderIncome();
}
$("#addEmployer").onclick = () => addEmployer();

function incomeTotals() {
  const emps = state.employers.filter(inYear);
  const sum = (k, list = emps) => list.reduce((s, e) => s + (e.fields[k] || 0), 0);
  const of = (who) => sum("taxable_income", emps.filter((e) => ownerOf(e).owner === who));
  return { income: sum("taxable_income"), tax: sum("tax_withheld"), count: emps.length, filer: of("filer"), spouse: of("spouse") };
}

// The extra rows that the official simulator adds to the income: those from work and those that are not
const INCOME_GROUPS = ["194", "059"];       // one row of each group
const TAX_CODES = ["040", "043"];
function extraTotals() {
  const income = state.meta.amounts.filter((g) => g.rows.some((r) => INCOME_GROUPS.includes(r.codes[0]))).flatMap((g) => g.rows);
  const items = (rows) => rows.flatMap((r) => r.codes.map((code, i) => ({ code, amount: state.amounts[code] || 0,
    he: r.he + (r.codes.length === 2 && isMarried() ? ` (${donorLabel(i ? "spouse" : "filer")})` : ""), spouse: i === 1 }))).filter((x) => x.amount && (!x.spouse || isMarried()));
  const rows = amountRows();
  const sum = (list) => list.reduce((s, x) => s + x.amount, 0);
  const extra = items(rows.filter((r) => income.includes(r))), tax = items(rows.filter((r) => TAX_CODES.includes(r.codes[0])));
  const other = items(rows.filter((r) => !income.includes(r) && !TAX_CODES.includes(r.codes[0])));
  return { extra, other, income: sum(extra), tax: sum(tax) };
}

function renderIncomeTotals() {
  const t = incomeTotals(), more = extraTotals();
  const lines = (list) => list.map((x) => `<div class="label">${esc(x.he)}: ${fmt(x.amount)}</div>`).join("");
  $("#incomeTotals").innerHTML = `
    <div class="tile"><div class="label">משכורת, ${t.count === 1 ? "מעסיק אחד" : `${t.count} מעסיקים`}</div><div class="value">${fmt(t.income)}</div>${t.spouse ? `<div class="label">${esc(donorLabel("filer"))} ${fmt(t.filer)} · ${esc(donorLabel("spouse"))} ${fmt(t.spouse)}</div>` : ""}</div>
    <div class="tile"><div class="label">הכנסות נוספות</div><div class="value">${fmt(more.income)}</div>${lines(more.extra)}</div>
    <div class="tile"><div class="label">סך כל ההכנסות</div><div class="value">${fmt(t.income + more.income)}</div></div>
    <div class="tile"><div class="label">סך המס שנוכה</div><div class="value">${fmt(t.tax + more.tax)}</div>${more.tax ? `<div class="label">ממשכורת ${fmt(t.tax)} · מהכנסות אחרות ${fmt(more.tax)}</div>` : ""}</div>`;
  $("#incomeNotes").innerHTML = more.other.length ? `נרשמו גם, ולא נכללים בסך ההכנסות: ${more.other.map((x) => `${esc(x.he)} ${x.code === "054" ? showNum(x.amount) : fmt(x.amount)}`).join(" · ")}` : "";
  $("#extraNow").innerHTML = more.income ? `<b>נרשמו עד עכשיו: ${fmt(more.income)}.</b>` : "";
}
$("#toAmounts").onclick = () => showSection($("#amountsCard h2"));

// ---------- 3. donations ----------
function renderDonations() {
  const tbody = $("#donationTable tbody");
  tbody.innerHTML = "";
  if (!state.receipts.length) addReceipt(false);
  for (const r of state.receipts) {
    const tr = document.createElement("tr");
    const cell = (el, cls) => { const td = document.createElement("td"); if (cls) td.className = cls; td.append(el); tr.append(td); };
    const inc = document.createElement("input");
    inc.type = "checkbox";
    inc.checked = r.include;
    inc.onchange = () => { r.include = inc.checked; refreshCalc(); };
    cell(inc, "check");
    if (r.docId) {
      const span = document.createElement("span");
      span.innerHTML = file(r.source_file) + (state.receipts.some((x) => x !== r && x.docId === r.docId) ? ` <span class="muted small">${esc(pagesOf(r))}</span>` : "") + viewButton(r.docId);
      const name = document.createElement("input");
      name.placeholder = "שם המוסד לא זוהה";
      name.setAttribute("aria-label", `שם המוסד בקבלה ${r.source_file}`);
      name.value = r.institution_name || "";
      name.oninput = () => (r.institution_name = name.value.trim());
      name.onchange = () => { if (renameInstitution(r)) renderDonations(); };
      const box = document.createElement("div");
      box.append(name, span);
      cell(box);
    } else {
      const desc = document.createElement("input");
      desc.placeholder = "שם המוסד";
      desc.value = r.source_file || "";
      desc.oninput = () => (r.source_file = desc.value);
      cell(desc);
    }
    const inst = document.createElement("input");
    inst.dir = "ltr"; inst.inputMode = "numeric"; inst.placeholder = "58xxxxxxx";
    inst.value = r.institution_number || "";
    inst.oninput = () => (r.institution_number = inst.value);
    cell(inst);
    const date = document.createElement("input");
    date.dir = "ltr"; date.placeholder = "dd/mm/yyyy";
    date.value = r.date || "";
    date.oninput = () => { r.date = date.value; refreshCalc(); };
    cell(date);
    cell(moneyInput(r.amount, (v) => { r.amount = v; showOwner(); refreshCalc(); }));
    const owner = document.createElement("select");
    owner.setAttribute("aria-label", "על שם מי הקבלה");
    owner.innerHTML = `<option value="">על שם מי?</option><option value="filer">${esc(donorLabel("filer"))}</option><option value="spouse">${esc(donorLabel("spouse"))}</option>`;
    const why = document.createElement("div");
    why.className = "owner-note hint";
    const showOwner = () => {
      const who = receiptOwner(r);
      const unknown = !who.owner && r.amount > 0;
      owner.value = who.owner;
      for (const o of owner.options) o.disabled = who.by === "name" && o.value !== who.owner;
      owner.classList.toggle("invalid", unknown);
      why.textContent = who.by === "both" ? `✓ שני השמות מופיעים, ולכן אצל ${firstName.filer() || "בן הזוג הרשום"}`
        : who.by === "name" ? "✓ רק השם הזה מופיע בקבלה"
        : !unknown ? "" : r.docId ? "לא מצאנו בקבלה את השמות שלכם. צריך לבחור." : "צריך לבחור.";
    };
    owner.onchange = () => { r.owner = owner.value; showOwner(); refreshCalc(); };
    showOwner();
    const ownerBox = document.createElement("div");
    ownerBox.append(owner, why);
    cell(ownerBox);
    const del = document.createElement("button");
    del.className = "icon-btn"; del.textContent = "✕"; del.title = "הסרה";
    del.onclick = () => {
      state.receipts = state.receipts.filter((x) => x !== r);
      if (r.docId && !state.receipts.some((x) => x.docId === r.docId)) removeDoc(r.docId);
      renderDonations();
    };
    cell(del);
    tbody.append(tr);
  }
  refreshCalc();
}

// A corrected name holds for every receipt of the same institution, also for ones uploaded later
function renameInstitution(r) {
  const key = r.institution_number || r.read_name;
  if (!key || !r.institution_name) return false;
  state.renamed[key] = r.institution_name;
  const same = state.receipts.filter((x) => x !== r && x.docId && (x.institution_number || x.read_name) === key && x.institution_name !== r.institution_name);
  for (const x of same) x.institution_name = r.institution_name;
  return same.length > 0;
}

function addReceipt(render = true) {
  state.receipts.push({ id: nextId++, docId: null, owner: "", source_file: "", institution_number: "", date: "", amount: null, include: true });
  if (render) renderDonations();
}
$("#addReceipt").onclick = () => addReceipt();

function renderDonationResult() {
  const d = state.calc;
  if (!d) return;
  const waiting = unownedReceipts().reduce((sum, r) => sum + r.amount, 0);
  $("#donationTiles").innerHTML = `
    <div class="tile"><div class="label">סה"כ מקבלות</div><div class="value">${fmt(d.total + d.spouse_total)}</div>${d.spouse_total || waiting ? `<div class="label">${esc(donorLabel("filer"))} ${fmt(d.total - waiting)} · ${esc(donorLabel("spouse"))} ${fmt(d.spouse_total)}${waiting ? ` · ממתין לבחירה ${fmt(waiting)}` : ""}</div>` : ""}</div>
    <div class="tile"><div class="label">תרומות דרך המעסיק (טופס 106)</div><div class="value">${fmt(d.via_employer)}</div></div>`;
  $("#donationNotes").innerHTML =
    repeatedReceipts().map((r) => `<li class="warn">${file(r.source_file || "קבלה ידנית")}: כבר יש קבלה עם אותו תאריך, סכום ומוסד. אם זו אותה תרומה, הורידו את הסימון "לכלול" מאחת מהן.</li>`).join("") +
    d.notes.map((n) => `<li>${esc(n)}</li>`).join("") +
    d.excluded.map((x) => `<li class="warn">${file(x.source_file)} לא נכללה: ${esc(x.reason)}</li>`).join("");
}

// ---------- form checkboxes ----------
const checkItems = () => state.meta.checkboxes.flatMap((g) => g.items);
const checkVisible = (item) => inFormYear(item) && (!item.married || isMarried()) && (!item.requires || state.checks.has(item.requires));
const activeChecks = () => checkItems().filter((i) => state.checks.has(i.key) && checkVisible(i)).map((i) => i.key);

function renderChecks() {
  $("#checksForm").innerHTML = state.meta.checkboxes.map((g) => `
    <fieldset class="checks"><legend>${esc(g.title)}</legend>${g.items.some((i) => i.exclusive === "scope") ? help("scope") : ""}${g.items.map((i) => `
      <div class="check-item" data-key="${i.key}"><label class="check-row"><input type="checkbox" name="${i.key}">
        <span><span class="check-text">${esc(i.he)}</span>${i.code ? ` <bdi class="code">${i.code}</bdi>` : ""}
        ${i.hint ? `<small class="hint">${esc(i.hint)}</small>` : ""}</span></label>${help(i.key)}</div>`).join("")}
    </fieldset>`).join("");
  syncChecks();
}

function syncChecks() {
  for (const item of checkItems()) {
    const row = $(`#checksForm [data-key="${item.key}"]`);
    row.hidden = !checkVisible(item);
    $("input", row).checked = state.checks.has(item.key);
    if (item.later) $(".check-text", row).textContent = state.year >= item.later.from ? item.later.he : item.he;
  }
  for (const set of $$("#checksForm fieldset")) set.hidden = $$(".check-item", set).every((row) => row.hidden);
  // from 2023 the form has one line for the main employer's address
  $('[name="spouse_employer_address"]').closest("label").hidden = state.year >= 2023;
  renderCredits();
}

$("#checksForm").addEventListener("change", (e) => {
  const item = checkItems().find((i) => i.key === e.target.name);
  if (e.target.checked) {
    state.checks.add(item.key);
    // options that contradict each other: the last choice wins
    for (const other of checkItems())
      if (item.exclusive && other !== item && other.exclusive === item.exclusive) state.checks.delete(other.key);
  } else state.checks.delete(item.key);
  syncChecks();
});

// ---------- credit-point details ----------
// Visible inputs: {key, type, min, max, label}
function creditInputs() {
  const { ages, children, rows, locality } = state.meta.credits;
  const married = isMarried();
  const out = [];
  for (const r of children)
    if (!r.who || (r.who === "married") === married)
      for (const a of ages)
        out.push({ key: `children_${r.code}_${a.key}`, type: "number", min: 0, max: 20, label: `${r.he}, ${a.he}` });
  for (const r of rows) {
    if (r.requires_any && !r.requires_any.some((k) => state.checks.has(k))) continue;
    r.keys.forEach((key, i) => {
      if (i === 0 || married) out.push({ ...r, key, label: r.he + (i ? " (בן/בת הזוג)" : "") });
    });
  }
  for (const r of locality) out.push({ ...r, key: r.keys[0], label: r.he });
  return out;
}

const activeCredits = () => Object.fromEntries(creditInputs().filter((i) => state.credits[i.key]).map((i) => [i.key, state.credits[i.key]]));

function creditErrors() {
  const { together, periods, first_year, last_year } = state.meta.credits;
  const values = activeCredits();
  const errors = [];
  for (const i of creditInputs()) {
    const v = values[i.key];
    if (!v || i.type === "text" || i.type === "choice") continue;
    const n = Number(i.type === "date" ? v.slice(0, 4) : v);
    const [min, max] = i.type === "number" ? [i.min, i.max] : [first_year, last_year];
    if (!Number.isInteger(n) || n < min || n > max) errors.push(`${i.label}: הערך צריך להיות בין ${min} ל-${max}`);
  }
  const labels = Object.fromEntries(creditInputs().map((i) => [i.key, i.label]));
  for (const group of together)
    for (const prefix of ["", "spouse_"]) {
      const keys = group.map((k) => prefix + k);
      const empty = keys.filter((k) => !values[k]);
      if (labels[keys[0]] && empty.length && empty.length < keys.length) errors.push(`חסר: ${empty.map((k) => labels[k]).join(", ")}`);
    }
  for (const [from, to] of periods) {
    if (values[to] && !values[from]) errors.push(`חסר: ${labels[from]}`);
    if (values[from]) {
      if (!values[to]) { if (Number(values[from].slice(0, 4)) > state.year) errors.push(`${labels[from]}: אחרי שנת ${state.year}`); }
      else if (values[from] > values[to]) errors.push(`${labels[from]}: התאריך מאוחר מתאריך הסיום`);
      else if (Number(values[from].slice(0, 4)) > state.year || Number(values[to].slice(0, 4)) < state.year)
        errors.push(`${labels[from]}: התקופה לא כוללת אף יום בשנת ${state.year}`);
    }
  }
  return errors;
}

function renderCredits() {
  const { ages, children, rows, locality, first_year, last_year } = state.meta.credits;
  const visible = new Map(creditInputs().map((i) => [i.key, i]));
  const code = (c) => (c ? ` <bdi class="code">${c}</bdi>` : "");
  const hint = (r) => (r.hint ? `<small class="hint">${esc(r.hint)}</small>` : "");
  const cell = (key, codeText) => {
    const i = visible.get(key);
    if (!i) return "<td></td>";
    if (i.type === "choice")
      return `<td><select name="${key}" aria-label="${esc(i.label)}"><option value="">בחירה</option>${i.options.map((o) => `<option value="${o.value}" ${state.credits[key] === o.value ? "selected" : ""}>${esc(o.he)}</option>`).join("")}</select></td>`;
    const attrs = i.type === "date" ? 'type="date"'
      : i.type === "text" ? `type="text" maxlength="${i.max}" list="localities"`
      : `type="number" step="1" min="${i.type === "year" ? first_year : i.min}" max="${i.type === "year" ? last_year : i.max}"`;
    return `<td><input ${attrs} name="${key}" aria-label="${esc(i.label)}" value="${esc(state.credits[key] || "")}">${code(codeText)}</td>`;
  };
  $("#childrenTable").innerHTML = `<thead><tr><th></th>${ages.map((a) => `<th>${esc(a.he)}</th>`).join("")}</tr></thead><tbody>` +
    children.filter((r) => visible.has(`children_${r.code}_born`)).map((r) =>
      `<tr><td>${esc(r.he)}${code(r.code)}${hint(r)}${help(`row_${r.code}`)}</td>${ages.map((a) => cell(`children_${r.code}_${a.key}`)).join("")}</tr>`).join("") + "</tbody>";
  const spouse = isMarried();
  $("#creditTable").innerHTML = `<thead><tr><th></th><th>${spouse ? "אני" : ""}</th>${spouse ? "<th>בן/בת הזוג</th>" : ""}</tr></thead><tbody>` +
    rows.filter((r) => visible.has(r.keys[0])).map((r) =>
      `<tr><td>${esc(r.he)}${hint(r)}${help(r.keys[0])}</td>${r.keys.slice(0, spouse ? 2 : 1).map((k, i) => cell(k, r.codes?.[i])).join("")}</tr>`).join("") + "</tbody>";
  $("#localityTable").innerHTML = `<tbody>${locality.map((r) => `<tr><td>${esc(r.he)}${hint(r)}${help(r.keys[0])}</td>${cell(r.keys[0])}</tr>`).join("")}</tbody>`;
  renderCreditErrors();
}

const renderCreditErrors = () => {
  $("#creditErrors").innerHTML = creditErrors().map((e) => `<li class="warn">${esc(e)}</li>`).join("");
};

// ---------- children by birth date ----------
// Where a child is counted -> the form rows
const CHILD_PLACES = [
  { key: "both", he: "ילד משותף, בחזקת שנינו", rows: ["260", "262"], married: true },
  { key: "mine", he: "בחזקתי", rows: ["260"], married: true },
  { key: "spouse", he: "בחזקת בן/בת הזוג בלבד", rows: ["262"], married: true },
  { key: "not_mine", he: "ילד שלי שאינו בחזקתי", rows: ["190"], married: true },
  { key: "not_spouse", he: "ילד של בן/בת הזוג שאינו בחזקתם", rows: ["291"], married: true },
  { key: "allowance", he: "בחזקתי, ואני מקבל/ת קצבת ילדים", rows: ["260"], married: false },
  { key: "no_allowance", he: "אינו בחזקתי, או שאינני מקבל/ת קצבה", rows: ["190"], married: false },
  { key: "single", he: "הורה יחיד: אין הורה שני רשום, או שנפטר", rows: ["260", "022"], married: false },
  { key: "none", he: "לא לכלול" },
];
const placesNow = () => CHILD_PLACES.filter((p) => p.married === undefined || p.married === isMarried());
const placeOf = (c) => placesNow().find((p) => p.key === c.place);
const ageInYear = (c) => (/^\d{4}-/.test(c.birth_date) ? state.year - Number(c.birth_date.slice(0, 4)) : null);

function ageKey(age) {
  if (age === null || age < 0 || age > 18) return null;
  if (age === 0) return "born";
  return state.meta.credits.ages.map((a) => a.key).find((k) => {
    const [from, to = from] = k.split("_").map(Number);
    return age >= from && age <= to;
  });
}

let childrenUsed = false;   // the list has filled the table before, so it also clears it
function syncChildren() {
  const placed = state.children.filter((c) => placeOf(c) && ageKey(ageInYear(c)));
  if (!placed.length && !childrenUsed) return;
  childrenUsed = placed.length > 0;
  for (const key of Object.keys(state.credits)) if (key.startsWith("children_")) delete state.credits[key];
  for (const c of placed)
    for (const row of placeOf(c).rows) {
      const key = `children_${row}_${ageKey(ageInYear(c))}`;
      state.credits[key] = String(Number(state.credits[key] || 0) + 1);
    }
}

const unplacedChildren = () => state.children.filter((c) => ageKey(ageInYear(c)) && !placeOf(c)).length;

function renderChildren() {
  const box = $("#childList");
  box.innerHTML = "";
  for (const c of state.children) {
    const age = ageInYear(c);
    const note = age === null ? "" : age < 0 ? `נולד/ה אחרי ${state.year}, לא נספר/ת` : age > 18 ? `מעל גיל 18 בשנת ${state.year}, לא נספר/ת`
      : age === 0 ? `נולד/ה בשנת ${state.year}` : `מלאו ${age} בשנת ${state.year}`;
    const row = document.createElement("div");
    row.className = "child-row";
    row.innerHTML = `<input type="date" aria-label="תאריך לידה של ילד" value="${esc(c.birth_date)}">
      <select aria-label="איפה הילד נספר"><option value="">איפה הילד נספר?</option>${placesNow().map((p) => `<option value="${p.key}">${esc(p.he)}</option>`).join("")}</select>
      <span class="muted small">${note}</span>
      ${state.children.length > 1 && placeOf(c) ? '<button type="button" class="btn" data-all>כך לכולם</button>' : ""}
      <button type="button" class="icon-btn" title="הסרה" data-del>✕</button>`;
    const [date, select] = [$("input", row), $("select", row)];
    select.value = placeOf(c)?.key || "";
    select.disabled = !ageKey(age);
    const update = () => { syncChildren(); renderChildren(); renderCredits(); };
    date.onchange = () => { c.birth_date = date.value; update(); };
    select.onchange = () => { c.place = select.value; update(); };
    $("[data-del]", row).onclick = () => { state.children = state.children.filter((x) => x !== c); update(); };
    const all = $("[data-all]", row);
    if (all) all.onclick = () => { for (const x of state.children) x.place = c.place; update(); };
    box.append(row);
  }
}
$("#addChild").onclick = () => { state.children.push({ id: nextId++, docId: null, birth_date: "", place: "" }); renderChildren(); };

for (const table of ["#childrenTable", "#creditTable", "#localityTable"]) {
  $(table).addEventListener("input", (e) => { state.credits[e.target.name] = e.target.value.trim(); });
  $(table).addEventListener("change", renderCreditErrors);
}

// ---------- calculation ----------
function payload() {
  const personal = {};
  const forms = [$("#personalForm"), $("#bankForm")];
  if (isMarried()) forms.push($("#spouseForm"));
  for (const form of forms)
    for (const [k, v] of new FormData(form).entries()) personal[k] = String(v).trim();
  return {
    year: state.year,
    employers: state.employers.map((e) => ({
      source_file: e.source_file, owner: ownerOf(e).owner || "filer", employer_name: e.employer_name, employer_tax_file: e.employer_tax_file,
      tax_year: e.tax_year, fields: Object.fromEntries(Object.entries(e.fields).filter(([, v]) => v !== null && v !== undefined)),
    })),
    receipts: state.receipts.filter((r) => r.amount).map((r) => ({ source_file: r.source_file, owner: receiptOwner(r).owner || "filer", amount: r.amount, date: r.date, include: r.include })),
    checks: activeChecks(),
    credits: activeCredits(),
    amounts: Object.fromEntries(amountRows().flatMap((r) => r.codes).filter((c) => state.amounts[c]).map((c) => [c, state.amounts[c]])),
    personal,
  };
}

let calcTimer;
function refreshCalc() {
  clearTimeout(calcTimer);
  calcTimer = setTimeout(async () => {
    const res = await fetch("/api/donations", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload()) });
    if (!res.ok) return;
    state.calc = await res.json();
    renderDonationResult();
  }, 250);
}

// ---------- 5. summary ----------
function renderSummary() {
  renderMissing();
  renderSimResult();
  renderAttachments();
}

const isMarried = () => $("#personalForm").elements.marital_status.value === "נשוי/אה";

// ---------- what to submit with the form ----------
// By the list on page 3 of Form 135 and on its page at gov.il. One rule for each document.
const WITHHOLDING_CODES = ["040", "043", "060", "067", "157", "141", "050", "053", "078", "126", "142", "256", "054"];

function attachments() {
  const credits = activeCredits(), checks = new Set(activeChecks()), { amounts } = payload();
  const married = isMarried();
  const list = [];
  const docsFor = (type, who) => state.docs.filter((d) => d.status === "done" && d.doc_type === type && (!who || !supportType(d).personal || [who, ""].includes(supportOwner(d))));
  const add = (type, he, note = "", who = "") => list.push({ he: who && married ? `${he} (${donorLabel(who)})` : he, note, docs: docsFor(type, who), type });
  const filesOf = (items) => state.docs.filter((d) => items.some((x) => x.docId === d.id));
  const byHand = (items, name) => items.filter((x) => !state.docs.some((d) => d.id === x.docId)).map((x) => name(x) || "ללא שם");

  const jobs = state.employers.filter((e) => inYear(e) && hasAmounts(e));
  list.push({ he: `טופסי 106 לשנת ${state.year}, מכל המעסיקים${married ? " של שניכם" : ""}`, docs: filesOf(jobs), lacking: byHand(jobs, (e) => e.employer_name) });
  const gifts = state.receipts.filter(receiptCounts);
  if (gifts.length) list.push({ he: "קבלות על תרומות", note: "קבלות מקוריות, או קבלות דיגיטליות חתומות", docs: filesOf(gifts), lacking: byHand(gifts, (r) => r.institution_name || r.source_file) });
  add("bank_proof", "אסמכתה על חשבון הבנק", "צילום המחאה או אישור מהבנק");
  if (credits.locality || credits.locality_2) add("form_1312a", "אישור תושבות מהרשות המקומית, טופס 1312א");
  if (credits.security_income) add("activity", "אישור על תוספת פעילות רמה א");
  for (const [who, prefix] of [["filer", ""], ["spouse", "spouse_"]]) {
    if (who === "spouse" && !married) continue;
    const [own, i] = [(k) => credits[prefix + k], who === "filer" ? 0 : 1];
    if (own("discharge_year")) add("discharge", "תעודת שחרור או אישור על סיום שירות", "", who);
    if (own("study_year") || own("residency_year")) add("studies", "טופס 119 ואישור זכאות לתואר או לתעודת מקצוע", "", who);
    if (own("aliyah_date")) add("immigrant", "צילום תעודת עולה", "", who);
    if (own("return_date")) add("returning", "צילום תעודת תושב חוזר", "", who);
    if (credits[["code_023", "code_131"][i]]) add("child_disability", "אישורים על ילד נטול יכולת", "טופס 116א ואישור רפואי (טופס 127). ללקות למידה: אישור ועדת השמה", who);
    if (credits[["code_361", "code_362"][i]]) add("newborn_delay", "טופס 116ד, דחיית נקודת זיכוי", "", who);
    if (amounts[["194", "196"][i]] || amounts[["250", "270"][i]]) add("btl", "אישורים מהביטוח הלאומי על התקבולים", "", who);
    if (amounts[["258", "272"][i]]) add("severance", "אישור על הקצבה או המענק", "למי שפרש מעבודה: העתק טופס 161", who);
    if (["112", "206", "135", "140", "268", "113", "207", "180", "240", "269"].slice(i * 5, i * 5 + 5).some((c) => amounts[c])) add("insurance", "אישורים על תשלומים לקופות גמל ולביטוח", "", who);
    if (amounts[["132", "232"][i]]) add("child_disability", "טפסים 127 ו-116א וקבלות על החזקת בן משפחה במוסד", "", who);
  }
  if (checks.has("blind_disabled")) add("exemption", "תעודת עיוור, או אישור פקיד השומה על נכות");
  if ($("#personalForm").elements.marital_status.value === "גרוש/ה" || ["code_028", "code_153", "code_029", "code_129"].some((k) => checks.has(k)))
    add("divorce", "פסק דין או קביעה שיפוטית על הגירושין, ואסמכתאות על תשלום מזונות");
  if (WITHHOLDING_CODES.some((c) => (c === "040" ? (amounts[c] || 0) > btlTotals()[c] : amounts[c]))) add("withholding", "טופסי 867, 857 או 837", "על ריבית, ניירות ערך והכנסות ממשלמים אחרים");
  return list;
}

const attachMissing = (a) => !a.docs.length || a.lacking?.length > 0;

function renderAttachments() {
  const list = attachments();
  $("#attachList").innerHTML = `<li class="have"><b>טופס 135 שהופק כאן</b><div class="small muted">${isMarried() ? "עם תאריך והחתימות של שניכם" : "עם תאריך וחתימה"}</div></li>` + list.map((a) => `
    <li class="${attachMissing(a) ? "lack" : "have"}"><b>${esc(a.he)}</b>${a.note ? `<div class="small muted">${esc(a.note)}</div>` : ""}
      ${a.docs.length > 6 ? `<details class="small"><summary>${a.docs.length} קבצים</summary>${a.docs.map((d) => `<div>${file(d.name)}${viewButton(d.id)}</div>`).join("")}</details>` : a.docs.map((d) => `<div class="small">${file(d.name)}${viewButton(d.id)}</div>`).join("")}
      ${a.lacking?.length ? `<div class="small warn-text">הוזן ידנית, ועוד לא הועלה קובץ: ${esc(a.lacking.join(", "))}</div>` : !a.docs.length ? '<div class="small warn-text">עוד לא הועלה כאן. צריך להשיג ולצרף.</div>' : ""}</li>`).join("");
  const used = new Set(list.flatMap((a) => a.docs));
  const rest = state.docs.filter((d) => d.status === "done" && !d.error && !used.has(d));
  const line = (title, docs) => (docs.length ? `<p class="small muted">${title}: ${docs.map((d) => file(d.name)).join(", ")}</p>` : "");
  const optional = rest.filter((d) => d.doc_type === "id_appendix");
  const yearOf = (x) => x.tax_year || Number(/(\d{4})$/.exec(x.date || "")?.[1]);
  const otherYear = rest.filter((d) => {
    const parts = [...state.employers, ...state.receipts].filter((x) => x.docId === d.id);
    return parts.length && parts.every((x) => yearOf(x) && yearOf(x) !== state.year);
  });
  $("#attachOther").innerHTML = line("הספח שימש רק למילוי הפרטים, ולא מופיע ברשימת המסמכים של רשות המסים", optional)
    + line(`לא נכללים בבקשה לשנת ${state.year}, ולכן לא מצרפים`, otherYear)
    + line("העליתם גם את אלה, אבל שום פרט שמילאתם לא מבוסס עליהם. בדקו אם חסר משהו בשלבים הקודמים", rest.filter((d) => !optional.includes(d) && !otherYear.includes(d)));

  const deadline = new Date(state.year + 6, 11, 31), days = Math.round((deadline - new Date().setHours(0, 0, 0, 0)) / 86400000);
  const link = (url, he) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${he}</a>`;
  $("#submitHow").innerHTML = `
    <div class="alert ${days < 90 ? "warn" : "info"}">${days < 0 ? `המועד להגשת בקשה לשנת ${state.year} עבר ב-31.12.${state.year + 6}.` : `אפשר להגיש בקשה לשנת ${state.year} עד 31.12.${state.year + 6}.${days < 90 ? (days ? ` ${days === 1 ? "נשאר יום אחד" : `נשארו ${days} ימים`}.` : " זה היום האחרון.") : ""}`}</div>
    <ul class="steps-list">
      <li><b>באינטרנט:</b> ב${link("https://www.gov.il/he/service/itc135", "דף השירות של רשות המסים")} נכנסים למערכת לפתיחת תיק להחזר מס, מזדהים, ממלאים בה את הנתונים לפי הטופס שהופק כאן ומצרפים קבצים של כל המסמכים.</li>
      <li><b>בפניות הציבור:</b> שולחים את הטופס החתום ואת המסמכים ב${link("https://go.gov.il/InfoCenter", "מערכת פניות הציבור")} של רשות המסים.</li>
      <li><b>במשרד השומה:</b> מוסרים את הטופס המודפס והמסמכים. כדאי להביא עוד עותק של הטופס ולבקש עליו חותמת כאישור הגשה.</li>
    </ul>
    <p class="small muted">שמרו אצלכם עותק של הטופס ושל כל המסמכים.</p>`;
}

// ---------- bank account ----------
const BANK_FIELDS = { bank_name: "מספר הבנק", bank_branch: "סניף", bank_account: "מספר חשבון" };
const missingBank = () => Object.entries(BANK_FIELDS).filter(([k]) => !$("#bankForm").elements[k].value.trim()).map(([, he]) => he);

function renderBank() {
  const missing = missingBank();
  $("#bankCard").classList.toggle("filled", !missing.length);
  $("#bankBadge").className = `badge ${missing.length ? "warn" : "ok"}`;
  $("#bankBadge").textContent = !missing.length ? "מולא" : missing.length === 3 ? "צריך למלא כדי לקבל את ההחזר" : `חסר: ${missing.join(", ")}`;
}
$("#bankForm").addEventListener("input", renderBank);
$("#missing").addEventListener("click", (e) => {
  if (!e.target.matches("[data-bank]")) return;
  go(4);
  $("#bankCard").scrollIntoView({ block: "center" });
  $$("#bankForm input").find((i) => !i.value.trim())?.focus({ preventScroll: true });
});

function renderMissing() {
  renderSignatures();
  const missing = [];
  const check = (form, need) => {
    for (const [k, label] of Object.entries(need)) if (!form.elements[k].value.trim()) missing.push(label);
  };
  const form = $("#personalForm");
  check(form, { first_name: "שם פרטי", last_name: "שם משפחה", id_number: "מספר תעודת זהות",
                birth_date: "תאריך לידה", sex: "מין", marital_status: "מצב משפחתי בשנת המס" });
  const id = form.elements.id_number.value.trim();
  if (id && !validIsraeliId(id)) missing.push("מספר תעודת זהות תקין");
  if (isMarried()) {
    const sp = $("#spouseForm");
    check(sp, { spouse_birth_date: "תאריך לידה של בן/בת הזוג", spouse_sex: "מין של בן/בת הזוג" });
    const sid = sp.elements.spouse_id_number.value.trim();
    if (sid && !validIsraeliId(sid)) missing.push("מספר זהות תקין של בן/בת הזוג");
  }
  if (!incomeTotals().income && !extraTotals().income) missing.push("הכנסות");
  missing.push(...ownerErrors());
  if (unplacedChildren()) missing.push('בחירה איפה כל ילד נספר, בשלב "פרטים אישיים"');
  const scope = activeChecks().some((k) => k === "income_both" || k === "income_own");
  $("#missing").innerHTML = (missing.length ? `<li class="warn">חסרים פרטים: ${missing.join(", ")}</li>` : "") +
    (scope ? "" : `<li>לא סומן על הכנסות של מי הדו"ח. אפשר לסמן בשלב "פרטים אישיים", תחת "סימונים בטופס".</li>`);
  const bank = missingBank();
  if (bank.length) $("#missing").insertAdjacentHTML("beforeend", `<li class="warn">חשבון הבנק לקבלת ההחזר לא מולא${bank.length < 3 ? ` עד הסוף. חסר: ${bank.join(", ")}` : ""}. <button type="button" class="view-btn" data-bank>למילוי עכשיו</button></li>`);
  const errors = creditErrors();
  $("#missing").insertAdjacentHTML("beforeend", errors.map((e) => `<li class="warn">פרטים לנקודות זיכוי. ${esc(e)}</li>`).join(""));
  $("#generate").disabled = missing.length > 0 || errors.length > 0;
}

// Live ID validation (filer and spouse)
for (const idInput of $$("[name=id_number], [name=spouse_id_number]")) {
  idInput.addEventListener("input", () => { idInput.value = idInput.value.replace(/\D/g, ""); });
  idInput.addEventListener("blur", () => {
    const v = idInput.value.trim();
    const bad = v && !validIsraeliId(v);
    idInput.classList.toggle("invalid", !!bad);
    $(".err", idInput.parentElement).textContent = bad ? "מספר תעודת הזהות אינו תקין" : "";
    fillNames();
  });
}
$("#personalForm").elements.marital_status.addEventListener("change", () => {
  $("#spouseSection").hidden = !isMarried();
  syncChildren();
  renderChildren();
  syncChecks();
  renderCouple();
});
for (const f of ["#personalForm", "#spouseForm"])
  $(f).addEventListener("input", () => { renderCouple(); if (state.step === 5) renderMissing(); });

// ---------- swapping the registered spouse and the other one ----------
const CHECK_PAIRS = [["blind_filer", "blind_spouse"], ["code_029", "code_129"], ["code_028", "code_153"]];
const CHILD_ROW_PAIRS = [["260", "262"], ["190", "291"]];
const PLACE_SWAP = { mine: "spouse", spouse: "mine", not_mine: "not_spouse", not_spouse: "not_mine" };

function renderCouple() {
  $("#coupleBar").hidden = !isMarried();
  const name = (sel) => esc($(sel).value.trim() || "עוד לא מולא שם");
  $("#coupleNames").innerHTML = `בן הזוג הרשום, מגיש הבקשה: <b>${name("#personalForm [name=first_name]")}</b> · בן/בת הזוג, בן הזוג השני: <b>${name("#spouseForm [name=spouse_first_name]")}</b>`;
}

function swapKeys(obj, a, b) {
  const [first, second] = [obj[a] ?? null, obj[b] ?? null];
  obj[a] = second;
  obj[b] = first;
}

// Everything that belongs to one spouse changes sides; what the couple shares stays
function swapSpouses() {
  const mine = $("#personalForm").elements;
  for (const theirs of $("#spouseForm").elements) {
    const own = mine[theirs.name.replace("spouse_", "")];
    [own.value, theirs.value] = [theirs.value, own.value];
  }
  state.autoId = "";      // the user has just said who is who
  for (const e of [...state.employers, ...state.docs.flatMap((d) => d.payslip || d.support || [])]) e.owner = { filer: "spouse", spouse: "filer" }[e.owner] || "";
  for (const d of state.docs) if (d.support?.applied && supportType(d)?.personal) d.support.applied = { filer: "spouse", spouse: "filer" }[d.support.applied];
  for (const r of state.receipts) r.owner = { filer: "spouse", spouse: "filer" }[r.owner] || "";
  for (const r of state.meta.amounts.flatMap((g) => g.rows)) if (r.codes.length === 2) swapKeys(state.amounts, ...r.codes);
  swapKeys(state.autoAmounts, "194", "196");
  for (const r of state.meta.credits.rows) swapKeys(state.credits, ...r.keys);
  for (const [a, b] of CHILD_ROW_PAIRS)
    for (const age of state.meta.credits.ages) swapKeys(state.credits, `children_${a}_${age.key}`, `children_${b}_${age.key}`);
  for (const c of state.children) c.place = PLACE_SWAP[c.place] || c.place;
  const other = Object.fromEntries(CHECK_PAIRS.flatMap(([a, b]) => [[a, b], [b, a]]));
  state.checks = new Set([...state.checks].map((k) => other[k] || k));
  swapKeys(state.signatures, "filer", "spouse");
  for (const input of [mine.id_number, $("#spouseForm").elements.spouse_id_number]) input.dispatchEvent(new Event("blur"));
  syncChildren();
  renderChildren();
  syncChecks();
  go(state.step);

  const review = [];
  if (["phone", "email", "phone_other"].some((k) => mine[k].value)) review.push("הטלפון והמייל");
  if ($$("#bankForm input").some((i) => i.value)) review.push("חשבון הבנק");
  if (["income_own", "spouse_separate", "spouse_no_income"].some((k) => state.checks.has(k))) review.push('הסימונים תחת "הדו"ח הוא על"');
  $("#swapNote").textContent = `הוחלפתם. ${review.length ? `אלה לא הוחלפו, ולכן כדאי לבדוק אותם: ${review.join(", ")}. ` : ""}אם כבר חישבתם את ההחזר בסימולטור, צריך לחשב שוב.`;
}
$("#swapSpouses").onclick = swapSpouses;

// ---------- date and signatures ----------
const today = new Date();
$("#signDate").value = [today.getFullYear(), String(today.getMonth() + 1).padStart(2, "0"), String(today.getDate()).padStart(2, "0")].join("-");

function renderSignatures() {
  const box = $("#signatures");
  box.innerHTML = "";
  for (const who of isMarried() ? ["filer", "spouse"] : ["filer"]) {
    const role = { filer: "בן הזוג הרשום", spouse: "בן/בת הזוג" }[who];
    const title = !isMarried() ? "החתימה שלי" : firstName[who]() ? `החתימה של ${firstName[who]()} (${role})` : `חתימת ${role}`;
    const card = document.createElement("div");
    card.className = "signature";
    card.innerHTML = `<div>${esc(title)}</div>${state.signatures[who] ? `<img src="${state.signatures[who]}" alt="${esc(title)}">` : ""}
      <input type="file" accept=".jpg,.jpeg,.png" hidden aria-label="${esc(title)}">
      <button type="button" class="btn">${state.signatures[who] ? "החלפה בתמונה" : "בחירת תמונה"}</button>
      <button type="button" class="btn" data-draw>${state.signatures[who] ? "ציור מחדש" : "ציור חתימה"}</button>
      ${state.signatures[who] ? "" : '<span class="muted small">או גרירת תמונה לכאן</span>'}
      ${state.signatures[who] ? '<button type="button" class="btn" data-show>צפייה</button> <button type="button" class="btn" data-remove>הסרה</button>' : ""}<div class="err small"></div>`;
    const input = $("input", card);
    $("button", card).onclick = () => input.click();
    const send = async (image) => {
      const body = new FormData();
      body.append("file", image);
      const res = await fetch("/api/signature", { method: "POST", body });
      const r = await res.json();
      if (!res.ok) throw new Error(typeof r.detail === "string" ? r.detail : "התמונה לא נקראה");
      state.signatures[who] = r.image;
      renderSignatures();
    };
    $("[data-draw]", card).onclick = () => openPad(title, send);
    const read = async (image) => {
      if (!image) return;
      try {
        await send(image);
      } catch (err) {
        $(".err", card).textContent = err instanceof TypeError ? "אין חיבור לשרת" : err.message;
        input.value = "";
      }
    };
    input.onchange = () => read(input.files[0]);
    card.ondragover = (e) => { e.preventDefault(); card.classList.add("over"); };
    card.ondragleave = (e) => { if (!card.contains(e.relatedTarget)) card.classList.remove("over"); };
    card.ondrop = (e) => { e.preventDefault(); card.classList.remove("over"); read(e.dataTransfer.files[0]); };
    const show = async () => openViewer(await (await fetch(state.signatures[who])).blob(), title);
    for (const el of $$("[data-show], img", card)) el.onclick = show;
    const remove = $("[data-remove]", card);
    if (remove) remove.onclick = () => { delete state.signatures[who]; renderSignatures(); };
    box.append(card);
  }
}

$("#generate").addEventListener("click", async () => {
  const btn = $("#generate");
  btn.disabled = true;
  btn.textContent = "מפיק...";
  const signatures = Object.fromEntries(Object.entries(state.signatures).filter(([who, image]) => image && (who === "filer" || isMarried())));
  const signed = signatures.filer && (!isMarried() || signatures.spouse) && $("#signDate").value;
  const last = signed ? " ולבדוק את הסימונים לפני ההגשה" : ", לבדוק את הסימונים ולהשלים תאריך וחתימות לפני ההגשה";
  try {
    const res = await fetch("/api/form135", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...payload(), sign_date: $("#signDate").value, signatures }) });
    if (!res.ok) throw new Error(await res.text());
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `form135_${state.year}.pdf`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    const mode = res.headers.get("X-Form-Mode");
    $("#genNote").textContent = {
      official: `הטופס הרשמי מולא. יש לעבור עליו${last}.`,
      official_adapted: `הטופס מולא על גבי הטופס הרשמי, עם עדכון השנה ל-${state.year}. יש לעבור עליו${last}.`,
      summary: "עדיין אין תבנית של הטופס הרשמי, ולכן הופק דף ריכוז נתונים לפי קודים.",
    }[mode] || "";
    const lost = res.headers.get("X-Missing-Codes");
    if (lost) $("#genNote").textContent += ` שימו לב: לקודים האלה לא נמצאה משבצת בטופס, ויש להוסיף אותם ביד: ${lost}.`;
    $("#cleanupReady").hidden = false;
    $("#cleanupCard").classList.add("ready");
    toast("הקובץ ירד למחשב");
  } catch (err) {
    console.error(err);
    toast("ההפקה נכשלה. נסו שוב.");
  } finally {
    btn.textContent = "הפקת PDF";
    renderMissing();
  }
});

// ---------- official simulator ----------
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then((r) => r.json());

function simNote(html) { $("#simNote").innerHTML = html; }

function actionButton(label, onClick) {
  const b = document.createElement("button");
  b.className = "btn";
  b.textContent = label;
  b.style.marginTop = "8px";
  b.onclick = onClick;
  return b;
}

let simManual = [];   // details the user has to complete in the site's own wizards
let simInputs = "";   // what the open simulator window was filled with

// Only what affects the calculation, so that a corrected phone number does not make the result old
function calcInputs() {
  const p = payload();
  const personal = Object.fromEntries(["birth_date", "sex", "marital_status", "spouse_birth_date", "spouse_sex"].map((k) => [k, p.personal[k] || ""]));
  return JSON.stringify([p.year, personal, p.checks, p.credits, p.amounts,
    p.employers.map((e) => [e.owner, e.tax_year, e.fields]), p.receipts.map((r) => [r.owner, r.amount, r.date, r.include])]);
}

function renderSimResult() {
  const box = $("#simResult");
  if (!state.sim) { box.innerHTML = ""; return; }
  const { result, partial, inputs, time } = state.sim;
  const old = inputs !== calcInputs();
  const year = Number(result.year) || state.year;
  const [kind, title] = result.refund > 0 ? ["refund", `ההחזר לשנת ${year} לפי הסימולטור של רשות המסים`]
    : result.refund < 0 ? ["owe", `לפי הסימולטור של רשות המסים, לשנת ${year} אין החזר אלא חוב של`]
    : ["none", `לפי הסימולטור של רשות המסים, לשנת ${year} אין החזר ואין חוב`];
  const cols = [["filer", isMarried() ? firstName.filer() || "בן הזוג הרשום" : "אני"], ["spouse", firstName.spouse() || "בן/בת הזוג"], ["total", 'סה"כ']]
    .filter(([k]) => result.rows.some((r) => r[k] !== null));
  const cell = (n) => `<td class="amount"><bdi dir="ltr">${n === null ? "" : showNum(n)}</bdi></td>`;
  box.innerHTML = `
    ${old ? '<div class="alert warn">הנתונים השתנו מאז החישוב הזה. כדאי לחשב שוב.</div>' : ""}
    ${partial ? '<div class="alert warn">החישוב נעשה בלי חלק מהפרטים. הם מופיעים ברשימה שמעל, או שהופיעו בה כשחישבתם. אחרי שמשלימים אותם הסכום עשוי להשתנות.</div>' : ""}
    <div class="result ${kind}${old ? " old" : ""}"><div class="sub">${title}</div>${result.refund ? `<div class="big">${fmt(Math.abs(result.refund))}</div>` : ""}
      <div class="sub small">חושב ב-${esc(new Date(time).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" }))}</div></div>
    ${result.refund < 0 ? '<p class="small">לפני שמגישים, כדאי לבדוק שכל הסכומים נכונים ושלא חסר טופס 106 או פרט שמזכה בהנחה.</p>' : ""}
    <details class="breakdown"${box.querySelector(".breakdown")?.open ? " open" : ""}><summary>פירוט החישוב, עם הסבר לכל שורה</summary>
      <p class="small"><b>ניכוי</b> מקטין את ההכנסה שעליה משלמים מס. <b>זיכוי</b> יורד מהמס עצמו. <b>נקודת זיכוי</b> היא סכום קבוע שיורד מהמס${POINT_VALUE[year] ? `, ובשנת ${year} היא שווה ${fmt(POINT_VALUE[year])} לשנה` : ""}.</p>
      <table class="table compact"><thead><tr><th></th>${cols.map(([, he]) => `<th class="amount">${esc(he)}</th>`).join("")}</tr></thead>
      <tbody>${result.rows.map((r, i) => `<tr${i === result.rows.length - 1 ? ' class="total"' : ""}><td>${esc(resultLabel(r.label))}${RESULT_HELP[resultLabel(r.label)] ? ` <span class="row-help">${RESULT_HELP[resultLabel(r.label)]}</span>` : ""}</td>${cols.map(([k]) => cell(r[k])).join("")}</tr>`).join("")}</tbody></table></details>
    <p class="muted small">התוצאה מתבססת על הנתונים שהוזנו ואינה התחייבות של רשות המסים. היא לא כוללת ריבית והפרשי הצמדה.</p>`;
}

async function openSimulator() {
  if (!incomeTotals().income && !Object.keys(payload().amounts).length) return simNote('יש להזין קודם הכנסה ומס שנוכה בשלב "הכנסות".');
  if (!$("#personalForm").elements.marital_status.value) return simNote('יש לבחור קודם מצב משפחתי בשלב "פרטים אישיים". הוא קובע איך האתר מחשב.');
  const spouseForm = $("#spouseForm").elements, own = $("#personalForm").elements;
  const needed = [[own.birth_date, "תאריך לידה"], [own.sex, "מין"], ...(isMarried() ? [[spouseForm.spouse_birth_date, "תאריך לידה של בן/בת הזוג"], [spouseForm.spouse_sex, "מין של בן/בת הזוג"]] : [])]
    .filter(([input]) => !input.value).map(([, he]) => he);
  if (needed.length) return simNote(`כדי לחשב צריך למלא קודם בשלב "פרטים אישיים": ${needed.join(", ")}.`);
  if (ownerErrors().length) return simNote(`${ownerErrors().map(esc).join("<br>")}`);
  if (creditErrors().length) return simNote(`יש לתקן קודם את הפרטים לנקודות זיכוי: ${esc(creditErrors().join("; "))}`);
  simNote("פותח את הסימולטור...");
  simInputs = calcInputs();
  const r = await post("/api/simulator", payload());
  simManual = r.manual || [];
  if (r.error === "playwright_missing") {
    simNote(`כדי לפתוח את הסימולטור צריך רכיב בשם Playwright, שעדיין לא מותקן בסביבה שמריצה את הכלי.
      <br>אפשר להתקין אותו בלחיצה (לוקח כדקה):`);
    $("#simNote").appendChild(actionButton("התקנה עכשיו", installPlaywright));
    $("#simNote").insertAdjacentHTML("beforeend",
      `<div class="small" style="margin-top:8px">או ידנית בטרמינל: <bdi class="file">"${esc(r.python)}" -m pip install playwright</bdi></div>`);
  } else {
    simNote(`נפתח חלון חדש עם הסימולטור לשנת ${state.year}. אם מופיע תפריט בחירת שנה — בחרו את השנה, והסכומים ימולאו מעצמם.`);
    pollSimulator();
  }
}
$("#openSimulator").addEventListener("click", openSimulator);

async function installPlaywright() {
  simNote('<span class="spinner"></span> מתקין... זה יכול לקחת כדקה.');
  const r = await post("/api/simulator/install");
  if (r.ok) { simNote("ההתקנה הסתיימה. פותח את הסימולטור..."); openSimulator(); }
  else simNote(`ההתקנה נכשלה. אפשר לנסות ידנית בטרמינל: <bdi class="file">"${esc(r.python)}" -m pip install playwright</bdi>`);
}

let browserTried = false;      // the download starts by itself only once
async function installBrowser() {
  browserTried = true;
  simNote('<span class="spinner"></span> לא נמצא במחשב Chrome או Edge, ולכן יורד עכשיו דפדפן מתאים. זה קורה רק פעם אחת, ויכול לקחת כמה דקות.');
  const r = await post("/api/simulator/install-browser");
  if (r.ok) { simNote("הדפדפן הותקן. פותח את הסימולטור..."); openSimulator(); }
  else {
    simNote("הורדת הדפדפן נכשלה. בדקו את החיבור לאינטרנט ונסו שוב, או התקינו את Google Chrome:");
    $("#simNote").appendChild(actionButton("ניסיון נוסף", installBrowser));
  }
}

async function pollSimulator() {
  const r = await (await fetch("/api/simulator/status")).json();
  const live = {
    launching: "פותח דפדפן...",
    loading: "טוען את אתר רשות המסים...",
    choose_year: `החלון נפתח בדף הראשי של הסימולטור. בחרו בו את דו"ח השכירים לשנת ${state.year}, והסכומים ימולאו מעצמם.`,
    waiting_for_form: `החלון נפתח. אם מופיע תפריט או דף פתיחה — בחרו בו את דו"ח השכירים לשנת ${state.year}, והסכומים ימולאו מעצמם.`,
    calculating: '<span class="spinner"></span> הנתונים מולאו. מחשב...',
    calculated: 'החישוב הסתיים. חלון הסימולטור נשאר פתוח, ואפשר לעיין בו או לסגור אותו.',
    filled: r.detail === "result_not_read" ? "האתר חישב, אבל לא הצלחנו לקרוא משם את התוצאה. אפשר לראות אותה בחלון של הסימולטור." : `הנתונים מולאו בסימולטור, אבל האתר עדיין לא חישב.${r.detail && !String(r.detail).startsWith("filled=") ? ` ההודעה שלו: "${esc(r.detail)}".` : ""} השלימו את מה שחסר בחלון שלו ולחצו שם על "חישוב". התוצאה תופיע כאן.`,
  }[r.status];
  if (r.result) {
    const partial = !!(simManual.length || r.missing?.length);
    if (JSON.stringify(state.sim?.result) !== JSON.stringify(r.result) || state.sim.inputs !== simInputs || state.sim.partial !== partial) {
      state.sim = { result: r.result, partial, inputs: simInputs, time: Date.now() };
      renderSimResult();
    }
  }
  if (live) {
    const list = (title, items) => (items?.length ? `<div>${title}</div><ul class="steps-list">${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
    simNote(live + (!["filled", "calculated"].includes(r.status) ? "" :
      list("כך חישב האתר את הפרטים שמולאו באשפים שלו:", r.notes) +
      list("את אלה צריך להשלים שם:", simManual) +
      list("את אלה לא הצלחנו למלא. בדקו אותם באתר:", r.missing)));
    return setTimeout(pollSimulator, 1500);
  }
  if (r.status === "closed") return simNote("חלון הסימולטור נסגר.");
  if (r.status !== "error") return;
  if (r.detail === "browser_missing" && !browserTried) {
    installBrowser();
  } else if (r.detail === "browser_missing") {
    simNote("לא נמצא במחשב דפדפן Chrome או Edge. אפשר להתקין את Google Chrome, או להוריד דפדפן מתאים בלחיצה:");
    $("#simNote").appendChild(actionButton("הורדת דפדפן", installBrowser));
  } else if (String(r.detail).includes("net::ERR_")) {
    simNote("אין כרגע חיבור לאתר רשות המסים. בדקו את החיבור לאינטרנט ונסו שוב בעוד כמה דקות.");
  } else if (String(r.detail).startsWith("year_unavailable")) {
    simNote(`אתר רשות המסים החזיר דף שגיאה עבור שנת ${state.year}. ייתכן שהסימולטור לא כולל את השנה הזו (בדרך כלל הוא מציע רק את השנים האחרונות). אפשר לנסות שנה אחרת.`);
  } else if (String(r.detail).startsWith("site_error")) {
    simNote("אתר רשות המסים החזיר דף שגיאה כבר בדף הראשי. ייתכן שהאתר בתחזוקה — אפשר לנסות שוב מאוחר יותר.");
  } else if (String(r.detail).startsWith("form_not_found")) {
    simNote(`הטופס של הסימולטור לא הופיע תוך 5 דקות, ולכן הסכומים לא מולאו. אפשר ללחוץ שוב על הכפתור.
      <div class="small">הכתובת שנפתחה: <bdi class="file">${esc(String(r.detail).replace("form_not_found: ", ""))}</bdi></div>`);
  } else {
    simNote(`החלון נסגר או שהאתר לא נטען כמצופה. אפשר לנסות שוב.<div class="small">פרטים: <bdi class="file">${esc(r.detail)}</bdi></div>`);
  }
}

// ---------- init ----------
const ready = (async function init() {
  state.meta = await (await fetch("/api/meta")).json();
  $("#localities").innerHTML = state.meta.localities.map((n) => `<option value="${esc(n)}">`).join("");
  renderChecks();
  autoYear();
  go(1);
})();
