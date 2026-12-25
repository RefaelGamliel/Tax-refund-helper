// Front-end for the local Form 135 helper. All user data lives in this page's
// memory only; the local server is stateless.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const state = {
  meta: null,
  step: 1,
  docs: [],        // {id, name, status, doc_type_he, error, warnings}
  employers: [],   // {id, docId, source_file, employer_name, employer_tax_file, employee_id, tax_year, issuer_he, fields, found, warnings}
  receipts: [],    // {id, docId, source_file, institution_number, date, amount, include}
  year: null,
  yearTouched: false,
  extraPoints: null,
  checks: new Set(),   // Form 135 boxes marked by the user
  credits: {},         // credit-point numbers and dates, by key
  calc: null,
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
}

function go(n) {
  state.step = Math.max(1, Math.min(5, n));
  $$(".step").forEach((s) => (s.hidden = Number(s.dataset.step) !== state.step));
  renderStepper();
  if (state.step === 2) renderIncome();
  if (state.step === 3) renderDonations();
  if (state.step === 5) renderSummary();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

document.addEventListener("click", (e) => {
  if (e.target.matches("[data-next]")) go(state.step + 1);
  if (e.target.matches("[data-prev]")) go(state.step - 1);
});

// ---------- 1. documents ----------
const dz = $("#dropzone");
dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("over"); });
dz.addEventListener("dragleave", () => dz.classList.remove("over"));
dz.addEventListener("drop", (e) => { e.preventDefault(); dz.classList.remove("over"); upload([...e.dataTransfer.files]); });
$("#fileInput").addEventListener("change", (e) => { upload([...e.target.files]); e.target.value = ""; });

async function upload(files) {
  await Promise.all(files.map((f) => {
    const doc = { id: nextId++, name: f.name, file: f, status: "loading" };
    state.docs.push(doc);
    return sendDoc(doc);
  }));
}

// (re)send one document; opts: {password, doc_type}
async function sendDoc(doc, opts = {}) {
  state.employers = state.employers.filter((e) => e.docId !== doc.id);
  state.receipts = state.receipts.filter((r) => r.docId !== doc.id);
  Object.assign(doc, { status: "loading", error: "", error_code: "", warnings: [], summary: "" });
  renderDocs();
  const body = new FormData();
  body.append("files", doc.file);
  if (opts.password) body.append("password", opts.password);
  if (opts.doc_type) body.append("doc_type", opts.doc_type);
  try {
    const res = await fetch("/api/documents", { method: "POST", body });
    if (!res.ok) throw new Error(`שגיאת שרת (${res.status}): ${(await res.text()).slice(0, 200)}`);
    const [item] = await res.json();
    const badges = { password_required: "מוגן בסיסמה", wrong_password: "מוגן בסיסמה",
                     ocr_unavailable: "קובץ סרוק", unreadable: "לא נקרא" };
    Object.assign(doc, { status: "done", doc_type_he: badges[item.error_code] || item.doc_type_he,
                         error: item.error, error_code: item.error_code, warnings: [] });
    if (opts.password && !item.error_code?.includes("password")) doc.password = opts.password;
    if (item.employer) {
      const e = item.employer;
      const fields = {};
      const found = {};
      for (const [k, v] of Object.entries(e.fields)) { fields[k] = v.value; found[k] = v.value; }
      state.employers.push({ id: nextId++, docId: doc.id, ...e, fields, found });
      doc.warnings = e.warnings;
      doc.summary = `${e.employer_name || "מעסיק"} · שנת ${e.tax_year ?? "לא זוהתה"} · פורמט ${e.issuer_he}`;
      if (!Object.keys(e.fields).length) {
        doc.warnings = ["לא נמצא אף סכום בטופס. אפשר להזין את הסכומים ידנית בשלב הבא, ולשלוח לנו דוח אבחון (ראו README)."];
      }
      prefillId(e.employee_id);
    } else if (item.receipt) {
      const r = item.receipt;
      state.receipts.push({ id: nextId++, docId: doc.id, ...r, include: true });
      doc.warnings = r.warnings;
      doc.summary = r.amount ? `סכום ${fmt(r.amount)}${r.date ? " · " + r.date : ""}` : "";
    }
  } catch (err) {
    const msg = err instanceof TypeError ? "אין חיבור לשרת. ודאו שהחלון של python -m webapp עדיין פתוח." : String(err.message || err);
    Object.assign(doc, { status: "done", doc_type_he: "שגיאה", error: msg, error_code: "network" });
    console.error(err);
  }
  autoYear();
  renderDocs();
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
  } else if (d.error_code === "unknown_type" || d.error_code === "unreadable") {
    box.innerHTML = `<span class="small muted">זה בעצם:</span>
                     <button class="btn" data-t="form_106">טופס 106</button>
                     <button class="btn" data-t="donation_receipt">קבלה על תרומה</button>`;
    box.querySelectorAll("button").forEach((b) => {
      b.onclick = () => sendDoc(d, { doc_type: b.dataset.t, password: d.password });
    });
  } else {
    return null;
  }
  return box;
}

function prefillId(id) {
  const input = $("#personalForm [name=id_number]");
  if (id && !input.value) input.value = id;
}

function removeDoc(id) {
  state.docs = state.docs.filter((d) => d.id !== id);
  state.employers = state.employers.filter((e) => e.docId !== id);
  state.receipts = state.receipts.filter((r) => r.docId !== id);
  autoYear();
  renderDocs();
}

function renderDocs() {
  const ul = $("#docList");
  $("#noDocsHint").hidden = state.docs.length > 0;
  ul.innerHTML = "";
  for (const d of state.docs) {
    const li = document.createElement("li");
    let badge;
    if (d.status === "loading") badge = `<span class="spinner"></span>`;
    else if (d.error) badge = `<span class="badge err">${esc(d.doc_type_he)}</span>`;
    else if (d.warnings?.length) badge = `<span class="badge warn">${esc(d.doc_type_he)}</span>`;
    else badge = `<span class="badge ok">${esc(d.doc_type_he)}</span>`;
    li.innerHTML = `
      <div class="info">
        <div>${file(d.name)} &nbsp; ${badge}</div>
        ${d.summary ? `<div class="muted small" style="margin:2px 0 0">${esc(d.summary)}</div>` : ""}
        ${d.error ? `<div class="small" style="color:var(--err)">${esc(d.error)}</div>` : ""}
        ${d.warnings?.length ? `<ul class="warnings">${d.warnings.map((w) => `<li>⚠️ ${esc(w)}</li>`).join("")}</ul>` : ""}
      </div>`;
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
}

// ---------- 2. income ----------
function autoYear() {
  if (state.yearTouched) return;
  const counts = {};
  for (const e of state.employers) if (e.tax_year) counts[e.tax_year] = (counts[e.tax_year] || 0) + 1;
  const years = state.meta.years.map((y) => y.year);
  const best = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([y]) => Number(y)).find((y) => years.includes(y));
  state.year = best ?? state.year ?? years[years.length - 1];
}

function renderYear() {
  const sel = $("#yearSelect");
  sel.innerHTML = state.meta.years.map((y) => `<option value="${y.year}" ${y.year === state.year ? "selected" : ""}>${y.year}${y.fileable ? "" : " (לבדיקה בלבד)"}</option>`).join("");
  const info = state.meta.years.find((y) => y.year === state.year);
  const win = $("#windowWarning");
  win.hidden = !info || info.fileable;
  win.textContent = `שימו לב: חלפו יותר מ-6 שנים מסוף שנת ${state.year}, ולכן כבר לא ניתן לבקש עליה החזר. אפשר להשתמש בה לבדיקה בלבד.`;
  const warn = $("#yearWarning");
  warn.hidden = !info || info.verified;
  warn.textContent = `נתוני המס של ${state.year} (מדרגות, נקודת זיכוי, מינימום לתרומות) עדיין לא נבדקו מול מקור רשמי, ולכן הערכת ההחזר עשויה להיות לא מדויקת.`;
  const others = state.employers.filter((e) => e.tax_year && e.tax_year !== state.year);
  const box = $("#otherYears");
  box.hidden = !others.length;
  box.innerHTML = `טפסים משנה אחרת לא ייכללו בטופס הזה (כל שנה מוגשת בנפרד): ${others.map((e) => `${file(e.source_file)} (${e.tax_year})`).join(", ")}`;
}
$("#yearSelect").addEventListener("change", (e) => {
  state.year = Number(e.target.value);
  state.yearTouched = true;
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
      ? `${file(emp.source_file)} · תיק ניכויים ${esc(emp.employer_tax_file || "לא זוהה")} · פורמט ${esc(emp.issuer_he)}`
      : "הזנה ידנית";
    card.innerHTML = `<header><div style="flex:1"><div class="name-slot"></div><div class="meta">${meta}</div></div></header><div class="grid"></div>`;
    const name = document.createElement("input");
    name.className = "name-input";
    name.placeholder = "שם המעסיק";
    name.value = emp.employer_name || "";
    name.oninput = () => (emp.employer_name = name.value);
    $(".name-slot", card).appendChild(name);
    if (!emp.docId) {
      const del = document.createElement("button");
      del.className = "icon-btn";
      del.textContent = "✕";
      del.title = "הסרת מעסיק";
      del.onclick = () => { state.employers = state.employers.filter((x) => x !== emp); renderIncome(); };
      $("header", card).appendChild(del);
    }
    const grid = $(".grid", card);
    for (const f of state.meta.fields) {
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
  renderIncomeTotals();
}

function addEmployer(render = true) {
  state.employers.push({ id: nextId++, docId: null, source_file: "", employer_name: "", employer_tax_file: "",
                         tax_year: null, issuer_he: "", fields: {}, found: {}, warnings: [] });
  if (render) renderIncome();
}
$("#addEmployer").onclick = () => addEmployer();

function incomeTotals() {
  const emps = state.employers.filter(inYear);
  const sum = (k) => emps.reduce((s, e) => s + (e.fields[k] || 0), 0);
  return { income: sum("taxable_income"), tax: sum("tax_withheld"), count: emps.length };
}

function renderIncomeTotals() {
  const t = incomeTotals();
  $("#incomeTotals").innerHTML = `
    <div class="tile"><div class="label">סך הכנסה ממשכורת</div><div class="value">${fmt(t.income)}</div></div>
    <div class="tile"><div class="label">סך מס שנוכה</div><div class="value">${fmt(t.tax)}</div></div>
    <div class="tile"><div class="label">מעסיקים בשנת ${state.year}</div><div class="value">${t.count}</div></div>`;
}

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
      span.innerHTML = file(r.source_file);
      cell(span);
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
    cell(moneyInput(r.amount, (v) => { r.amount = v; refreshCalc(); }));
    const del = document.createElement("button");
    del.className = "icon-btn"; del.textContent = "✕"; del.title = "הסרה";
    del.onclick = () => {
      state.receipts = state.receipts.filter((x) => x !== r);
      if (r.docId) removeDoc(r.docId);
      renderDonations();
    };
    cell(del);
    tbody.append(tr);
  }
  refreshCalc();
}

function addReceipt(render = true) {
  state.receipts.push({ id: nextId++, docId: null, source_file: "", institution_number: "", date: "", amount: null, include: true });
  if (render) renderDonations();
}
$("#addReceipt").onclick = () => addReceipt();

function renderDonationResult() {
  const d = state.calc?.donations;
  if (!d) return;
  $("#donationTiles").innerHTML = `
    <div class="tile"><div class="label">סה"כ מקבלות</div><div class="value">${fmt(d.total)}</div></div>
    <div class="tile"><div class="label">תרומות דרך המעסיק (טופס 106)</div><div class="value">${fmt(d.via_employer)}</div></div>
    <div class="tile"><div class="label">זיכוי משוער (35%)</div><div class="value">${fmt(d.credit)}</div></div>`;
  $("#donationNotes").innerHTML =
    d.notes.map((n) => `<li>${esc(n)}</li>`).join("") +
    d.excluded.map((x) => `<li class="warn">${file(x.source_file)} לא נכללה: ${esc(x.reason)}</li>`).join("");
}

// ---------- form checkboxes ----------
const checkItems = () => state.meta.checkboxes.flatMap((g) => g.items);
const checkVisible = (item) => (!item.married || isMarried()) && (!item.requires || state.checks.has(item.requires));
const activeChecks = () => checkItems().filter((i) => state.checks.has(i.key) && checkVisible(i)).map((i) => i.key);

function renderChecks() {
  $("#checksForm").innerHTML = state.meta.checkboxes.map((g) => `
    <fieldset class="checks"><legend>${esc(g.title)}</legend>${g.items.map((i) => `
      <label class="check-row" data-key="${i.key}"><input type="checkbox" name="${i.key}">
        <span>${esc(i.he)}${i.code ? ` <bdi class="code">${i.code}</bdi>` : ""}
        ${i.hint ? `<small class="hint">${esc(i.hint)}</small>` : ""}</span></label>`).join("")}
    </fieldset>`).join("");
  syncChecks();
}

function syncChecks() {
  for (const item of checkItems()) {
    const row = $(`#checksForm [data-key="${item.key}"]`);
    row.hidden = !checkVisible(item);
    $("input", row).checked = state.checks.has(item.key);
  }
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
  const { ages, children, rows } = state.meta.credits;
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
  return out;
}

const activeCredits = () => Object.fromEntries(creditInputs().filter((i) => state.credits[i.key]).map((i) => [i.key, state.credits[i.key]]));

function creditErrors() {
  const { together, first_year, last_year } = state.meta.credits;
  const values = activeCredits();
  const errors = [];
  for (const i of creditInputs()) {
    const v = values[i.key];
    if (!v) continue;
    const n = Number(i.type === "date" ? v.slice(0, 4) : v);
    const [min, max] = i.type === "number" ? [i.min, i.max] : [first_year, last_year];
    if (!Number.isInteger(n) || n < min || n > max) errors.push(`${i.label}: הערך צריך להיות בין ${min} ל-${max}`);
  }
  const labels = Object.fromEntries(creditInputs().map((i) => [i.key, i.label]));
  for (const group of together)
    for (const prefix of ["", "spouse_"]) {
      const keys = group.map((k) => prefix + k);
      const empty = keys.filter((k) => !values[k]);
      if (empty.length && empty.length < keys.length) errors.push(`חסר: ${empty.map((k) => labels[k]).join(", ")}`);
    }
  return errors;
}

function renderCredits() {
  const { ages, children, rows, first_year, last_year } = state.meta.credits;
  const visible = new Map(creditInputs().map((i) => [i.key, i]));
  const code = (c) => (c ? ` <bdi class="code">${c}</bdi>` : "");
  const hint = (r) => (r.hint ? `<small class="hint">${esc(r.hint)}</small>` : "");
  const cell = (key, codeText) => {
    const i = visible.get(key);
    if (!i) return "<td></td>";
    const attrs = i.type === "date" ? 'type="date"'
      : `type="number" step="1" min="${i.type === "year" ? first_year : i.min}" max="${i.type === "year" ? last_year : i.max}"`;
    return `<td><input ${attrs} name="${key}" aria-label="${esc(i.label)}" value="${esc(state.credits[key] || "")}">${code(codeText)}</td>`;
  };
  $("#childrenTable").innerHTML = `<thead><tr><th></th>${ages.map((a) => `<th>${esc(a.he)}</th>`).join("")}</tr></thead><tbody>` +
    children.filter((r) => visible.has(`children_${r.code}_born`)).map((r) =>
      `<tr><td>${esc(r.he)}${code(r.code)}${hint(r)}</td>${ages.map((a) => cell(`children_${r.code}_${a.key}`)).join("")}</tr>`).join("") + "</tbody>";
  const spouse = isMarried();
  $("#creditTable").innerHTML = `<thead><tr><th></th><th>${spouse ? "אני" : ""}</th>${spouse ? "<th>בן/בת הזוג</th>" : ""}</tr></thead><tbody>` +
    rows.filter((r) => visible.has(r.keys[0])).map((r) =>
      `<tr><td>${esc(r.he)}${hint(r)}</td>${r.keys.slice(0, spouse ? 2 : 1).map((k, i) => cell(k, r.codes?.[i])).join("")}</tr>`).join("") + "</tbody>";
  renderCreditErrors();
}

const renderCreditErrors = () => {
  $("#creditErrors").innerHTML = creditErrors().map((e) => `<li class="warn">${esc(e)}</li>`).join("");
};

for (const table of ["#childrenTable", "#creditTable"]) {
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
      source_file: e.source_file, employer_name: e.employer_name, employer_tax_file: e.employer_tax_file,
      tax_year: e.tax_year, fields: Object.fromEntries(Object.entries(e.fields).filter(([, v]) => v !== null && v !== undefined)),
    })),
    receipts: state.receipts.filter((r) => r.amount).map((r) => ({ source_file: r.source_file, amount: r.amount, date: r.date, include: r.include })),
    extra_points: state.extraPoints || 0,
    checks: activeChecks(),
    credits: activeCredits(),
    personal,
  };
}

let calcTimer;
function refreshCalc() {
  clearTimeout(calcTimer);
  calcTimer = setTimeout(async () => {
    const res = await fetch("/api/estimate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload()) });
    if (!res.ok) return;
    state.calc = await res.json();
    renderDonationResult();
    if (state.step === 5) renderResult();
  }, 250);
}

// ---------- 5. summary ----------
$("#extraPoints").addEventListener("input", (e) => { state.extraPoints = parseNum(e.target.value); refreshCalc(); });

function renderSummary() {
  renderMissing();
  refreshCalc();
}

function renderResult() {
  const e = state.calc.estimate;
  const box = $("#result");
  if (!e.income) {
    box.className = "result none";
    box.innerHTML = `<div class="sub">כדי לחשב, יש להזין הכנסה ומס שנוכה בשלב "הכנסות".</div>`;
  } else if (e.refund > 0) {
    box.className = "result refund";
    box.innerHTML = `<div class="sub">החזר משוער</div><div class="big">${fmt(e.refund)}</div>
      <div class="sub">נוכה ${fmt(e.tax_withheld)} · המס המחושב ${fmt(e.tax_due)}</div>`;
  } else if (e.refund < 0) {
    box.className = "result owe";
    box.innerHTML = `<div class="sub">לפי החישוב נוכה פחות מס מהנדרש — הגשה עלולה ליצור חוב של</div>
      <div class="big">${fmt(-e.refund)}</div><div class="sub">כדאי לבדוק לפני ההגשה</div>`;
  } else {
    box.className = "result none";
    box.innerHTML = `<div class="sub">לפי החישוב אין החזר ואין חוב</div>`;
  }
  const num = (n) => new Intl.NumberFormat("he-IL").format(n);
  const rows = e.brackets.map((b) => `<tr><td>${b.rate}% על ההכנסה שבין ${num(b.from)} ל-${num(b.to)} ₪</td><td class="amount">${fmt(b.tax)}</td></tr>`).join("");
  $("#breakdown").innerHTML = `${rows}
    <tr><td>מס יסף</td><td class="amount">${fmt(e.surtax)}</td></tr>
    <tr><td>נקודות זיכוי (${e.credit_points})</td><td class="amount">${fmt(-e.credit_points_value)}</td></tr>
    <tr><td>זיכוי בגין תרומות</td><td class="amount">${fmt(-e.donation_credit)}</td></tr>
    <tr class="total"><td>המס המחושב</td><td class="amount">${fmt(e.tax_due)}</td></tr>`;
}

const isMarried = () => $("#personalForm").elements.marital_status.value === "נשוי/אה";

function renderMissing() {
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
  if (!incomeTotals().income) missing.push("הכנסה ממשכורת");
  const scope = activeChecks().some((k) => k === "income_both" || k === "income_own");
  $("#missing").innerHTML = (missing.length ? `<li class="warn">חסרים פרטים: ${missing.join(", ")}</li>` : "") +
    (scope ? "" : `<li>לא סומן על הכנסות של מי הדו"ח. אפשר לסמן בשלב "פרטים אישיים", תחת "סימונים בטופס".</li>`);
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
  });
}
$("#personalForm").elements.marital_status.addEventListener("change", () => {
  $("#spouseSection").hidden = !isMarried();
  syncChecks();
});
for (const f of ["#personalForm", "#spouseForm"])
  $(f).addEventListener("input", () => { if (state.step === 5) renderMissing(); });

$("#generate").addEventListener("click", async () => {
  const btn = $("#generate");
  btn.disabled = true;
  btn.textContent = "מפיק...";
  try {
    const res = await fetch("/api/form135", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload()) });
    if (!res.ok) throw new Error(await res.text());
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `form135_${state.year}.pdf`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    const mode = res.headers.get("X-Form-Mode");
    $("#genNote").textContent = {
      official: "הטופס הרשמי מולא. יש לעבור עליו, לבדוק את הסימונים ולחתום לפני ההגשה.",
      official_adapted: `הטופס מולא על גבי הטופס הרשמי, עם עדכון השנה ל-${state.year}. יש לעבור עליו, לבדוק את הסימונים ולחתום לפני ההגשה.`,
      summary: "עדיין אין תבנית של הטופס הרשמי, ולכן הופק דף ריכוז נתונים לפי קודים.",
    }[mode] || "";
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

async function openSimulator() {
  if (!incomeTotals().income) return simNote('יש להזין קודם הכנסה ומס שנוכה בשלב "הכנסות".');
  if (creditErrors().length) return simNote(`יש לתקן קודם את הפרטים לנקודות זיכוי: ${esc(creditErrors().join("; "))}`);
  simNote("פותח את הסימולטור...");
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

async function installBrowser() {
  simNote('<span class="spinner"></span> מוריד דפדפן... זה יכול לקחת כמה דקות.');
  const r = await post("/api/simulator/install-browser");
  if (r.ok) { simNote("הדפדפן הותקן. פותח את הסימולטור..."); openSimulator(); }
  else simNote("ההורדה נכשלה. אפשר להתקין את Google Chrome ולנסות שוב.");
}

async function pollSimulator() {
  const r = await (await fetch("/api/simulator/status")).json();
  const live = {
    launching: "פותח דפדפן...",
    loading: "טוען את אתר רשות המסים...",
    choose_year: `החלון נפתח בדף הראשי של הסימולטור. בחרו בו את דו"ח השכירים לשנת ${state.year}, והסכומים ימולאו מעצמם.`,
    waiting_for_form: `החלון נפתח. אם מופיע תפריט או דף פתיחה — בחרו בו את דו"ח השכירים לשנת ${state.year}, והסכומים ימולאו מעצמם.`,
    filled: "הסכומים והפרטים מולאו בסימולטור. השלימו את מה שחסר ולחצו שם על \"חישוב\".",
  }[r.status];
  if (live) {
    const list = (title, items) => (items?.length ? `<div>${title}</div><ul class="steps-list">${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
    simNote(live + (r.status !== "filled" ? "" :
      list('את אלה צריך להשלים שם בלחיצה על "למילוי", כי האתר שואל עליהם שאלות נוספות:', simManual) +
      list("את אלה לא הצלחנו למלא. בדקו אותם באתר:", r.missing)));
    return setTimeout(pollSimulator, 1500);
  }
  if (r.status === "closed") return simNote("חלון הסימולטור נסגר.");
  if (r.status !== "error") return;
  if (r.detail === "browser_missing") {
    simNote("לא נמצא דפדפן Chrome במחשב. אפשר להתקין את Google Chrome, או להוריד דפדפן מתאים בלחיצה:");
    $("#simNote").appendChild(actionButton("הורדת דפדפן", installBrowser));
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
(async function init() {
  state.meta = await (await fetch("/api/meta")).json();
  renderChecks();
  autoYear();
  go(1);
})();
