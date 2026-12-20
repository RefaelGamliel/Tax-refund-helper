// Budget helper UI. All text from receipts is inserted with textContent (never innerHTML).
const $ = (s) => document.querySelector(s);
const ILS = (n) => (n == null ? "—" : "₪" + Number(n).toLocaleString("he-IL", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const thisMonth = () => new Date().toISOString().slice(0, 7);
let CATS = [];
let draft = null;   // receipt being reviewed before saving

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}

async function api(path, opts = {}) {
  const res = await fetch("/api" + path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function status(msg, err = false) {
  const s = $("#status");
  s.hidden = !msg; s.textContent = msg || ""; s.className = "status" + (err ? " err" : "");
}

async function loadCats() { CATS = await api("/categories"); }
const catName = (id) => (CATS.find((c) => c.id === id) || { name: id }).name;

function catSelect(value, onchange) {
  const sel = h("select", { onchange: (e) => onchange(e.target.value) });
  const top = CATS.filter((c) => !c.parent);
  for (const c of top) {
    sel.append(h("option", { value: c.id }, c.name));
    for (const s of CATS.filter((x) => x.parent === c.id)) sel.append(h("option", { value: s.id }, "  └ " + s.name));
  }
  for (const c of CATS.filter((x) => x.parent && !top.find((t) => t.id === x.parent))) sel.append(h("option", { value: c.id }, c.name));
  sel.value = value;
  return sel;
}

// ---------------- tabs ----------------
document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
function showTab(name) {
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => (t.hidden = t.id !== "tab-" + name));
  ({ month: renderMonth, compare: renderCompare, list: renderList, cats: renderCats }[name] || (() => {}))();
}

// ---------------- add / review ----------------
$("#fileInput").addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  status("קורא את הקבלה… (צילום עובר OCR, זה יכול לקחת כמה שניות)");
  const fd = new FormData(); fd.append("file", f);
  try { review(await api("/analyze/file", { method: "POST", body: fd })); status(""); }
  catch (err) { status(err.message, true); }
  e.target.value = "";
});
$("#analyzeText").addEventListener("click", async () => {
  const text = $("#textInput").value.trim(); if (!text) return;
  status("מנתח…");
  try { review(await post("/analyze/text", { text })); status(""); } catch (err) { status(err.message, true); }
});
$("#manualExpense").addEventListener("click", () => review(blank("expense")));
$("#manualIncome").addEventListener("click", () => review(blank("income")));

function blank(kind) {
  return { kind, merchant: "", date: new Date().toISOString().slice(0, 10), total: null, purpose: "", notes: "",
           source: "manual", warnings: [], questions: [],
           items: [{ description: "", amount: 0, quantity: 1, category_id: kind === "income" ? "income" : "other",
                     confidence: 1, reason: "נבחר ידנית", purpose: "" }] };
}

function review(r) {
  draft = r;
  if (!r.date) r.date = new Date().toISOString().slice(0, 10);
  const box = $("#review"); box.replaceChildren();
  const isIncome = r.kind === "income";
  const field = (label, key, type = "text") => h("label", {}, label,
    h("input", { type, value: r[key] ?? "", oninput: (e) => (r[key] = type === "number" ? (e.target.value === "" ? null : +e.target.value) : e.target.value) }));

  const card = h("div", { class: "card" },
    h("h2", {}, isIncome ? "הכנסה" : "בדיקת הקבלה לפני שמירה"),
    (r.warnings || []).map((w) => h("div", { class: "warn" }, "⚠ " + w)),
    (r.questions || []).length ? h("div", { class: "warn" }, `❓ ${r.questions.length} פריטים לא זוהו בוודאות — מסומנים בצהוב. בחירת קטגוריה תילמד לפעם הבאה.`) : null,
    h("div", { class: "fields" },
      field(isIncome ? "מקור" : "בית עסק", "merchant"), field("תאריך", "date", "date"),
      field('סה"כ בקבלה', "total", "number"),
      field(isIncome ? "הערה" : "מטרת ההוצאה (לכל הקבלה)", "purpose")));

  const tbody = h("tbody");
  const totalCell = h("td", { class: "num" });
  const updTotal = () => (totalCell.textContent = ILS(r.items.reduce((a, i) => a + (+i.amount || 0), 0)));
  const drawRows = () => {
    tbody.replaceChildren();
    r.items.forEach((it, idx) => {
      const low = !isIncome && it.confidence < 0.5;
      tbody.append(h("tr", { class: low ? "row-low" : "" },
        h("td", {}, h("input", { value: it.description, placeholder: "תיאור", oninput: (e) => (it.description = e.target.value) })),
        h("td", {}, h("input", { class: "num", type: "number", step: "0.01", value: it.amount,
          oninput: (e) => { it.amount = +e.target.value; updTotal(); } })),
        isIncome ? null : h("td", {}, catSelect(it.category_id, (v) => { it.category_id = v; it.confidence = 1; it.reason = "תוקן ידנית"; drawRows(); }),
          h("span", { class: "conf" + (low ? " low" : "") }, it.reason || "")),
        isIncome ? null : h("td", {}, h("input", { value: it.purpose || "", placeholder: "מטרה (לא חובה)", oninput: (e) => (it.purpose = e.target.value) })),
        h("td", {}, h("button", { class: "btn small ghost danger", title: "מחיקה", onclick: () => { r.items.splice(idx, 1); drawRows(); } }, "✕"))));
    });
    updTotal();
  };
  drawRows();
  card.append(h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "פריט"), h("th", { class: "num" }, "סכום"),
      isIncome ? null : h("th", {}, "קטגוריה"), isIncome ? null : h("th", {}, "מטרה"), h("th", {}))),
    tbody,
    h("tfoot", {}, h("tr", {}, h("th", {}, 'סה"כ פריטים'), totalCell))));
  card.append(h("div", { class: "actions" },
    h("button", { class: "btn", onclick: () => { r.items.push({ description: "", amount: 0, quantity: 1,
      category_id: isIncome ? "income" : "other", confidence: 1, reason: "נבחר ידנית", purpose: "" }); drawRows(); } }, "+ פריט"),
    isIncome ? null : h("button", { class: "btn", onclick: reclassify }, "↻ סיווג אוטומטי לפריטים חדשים"),
    h("button", { class: "btn ok", onclick: saveDraft }, "💾 שמירה"),
    h("button", { class: "btn ghost", onclick: () => { draft = null; box.replaceChildren(); } }, "ביטול")));
  box.append(card);
}

async function reclassify() {
  const auto = draft.items.filter((i) => i.reason !== "תוקן ידנית" && i.reason !== "נבחר ידנית" || i.category_id === "other");
  const res = await post("/analyze/manual", { items: draft.items.map((i) => ({ ...i, category_id: auto.includes(i) ? null : i.category_id })),
    merchant: draft.merchant, date: draft.date, purpose: draft.purpose, kind: draft.kind, total: draft.total });
  draft.items = res.items; draft.questions = res.questions; review(draft);
}

async function saveDraft() {
  draft.items = draft.items.filter((i) => i.description || i.amount);
  if (!draft.items.length) return status("אין פריטים לשמירה", true);
  if (!draft.date) return status("חסר תאריך", true);
  try {
    const saved = await post("/receipts", draft);
    status(`נשמר ✓  (${saved.items.length} פריטים, ${ILS(saved.total ?? saved.items_total)})`);
    draft = null; $("#review").replaceChildren(); $("#textInput").value = "";
  } catch (err) { status(err.message, true); }
}

// ---------------- month ----------------
$("#monthPick").value = thisMonth();
$("#monthPick").addEventListener("change", renderMonth);
async function renderMonth() {
  const s = await api("/summary?month=" + $("#monthPick").value);
  const v = $("#monthView"); v.replaceChildren();
  const kpi = (label, val, cls = "") => h("div", { class: "kpi" }, h("div", { class: "l" }, label), h("div", { class: "v " + cls }, val));
  v.append(h("div", { class: "kpis" },
    kpi("הכנסות", ILS(s.income), "pos"), kpi("הוצאות", ILS(s.expenses), "neg"),
    kpi("מאזן", ILS(s.balance), s.balance >= 0 ? "pos" : "neg"), kpi("קבלות", s.receipts)));
  if (!s.by_category.length) return v.append(h("div", { class: "card empty" }, "אין הוצאות בחודש הזה עדיין"));
  const max = Math.max(...s.by_group.map((c) => c.amount));
  const catTable = (rows) => h("table", {}, h("tbody", {}, rows.map((c) => h("tr", {},
    h("td", {}, h("span", { class: "dot", style: `background:${c.color}` }), c.name),
    h("td", { style: "width:40%" }, h("div", { class: "bar" }, h("i", { style: `width:${(c.amount / max) * 100}%;background:${c.color}` }))),
    h("td", { class: "num" }, ILS(c.amount)), h("td", { class: "num" }, c.share + "%")))));
  v.append(h("div", { class: "two" },
    h("div", { class: "card" }, h("h2", {}, "לפי קטגוריה"), catTable(s.by_group),
      s.by_category.length !== s.by_group.length ? h("details", {}, h("summary", { class: "small muted" }, "פירוט כולל תת-קטגוריות"), catTable(s.by_category)) : null),
    h("div", {},
      h("div", { class: "card" }, h("h2", {}, "בתי עסק מובילים"),
        h("table", {}, h("tbody", {}, s.top_merchants.map((m) => h("tr", {}, h("td", {}, m.merchant), h("td", { class: "num" }, ILS(m.amount))))))),
      s.by_purpose.length ? h("div", { class: "card" }, h("h2", {}, "לפי מטרה"),
        h("table", {}, h("tbody", {}, s.by_purpose.map((m) => h("tr", {}, h("td", {}, m.purpose), h("td", { class: "num" }, ILS(m.amount))))))) : null)));
}

// ---------------- compare ----------------
$("#cmpLast").value = thisMonth();
["#cmpLast", "#cmpCount", "#cmpGroup"].forEach((s) => $(s).addEventListener("change", renderCompare));
const MONTHS_HE = ["ינו", "פבר", "מרץ", "אפר", "מאי", "יוני", "יולי", "אוג", "ספט", "אוק", "נוב", "דצמ"];
const mLabel = (m) => MONTHS_HE[+m.slice(5) - 1] + " " + m.slice(2, 4);
async function renderCompare() {
  const c = await api(`/compare?last=${$("#cmpLast").value}&count=${$("#cmpCount").value}&group=${$("#cmpGroup").checked}`);
  const v = $("#compareView"); v.replaceChildren();
  if (!c.categories.length && !c.totals.some((t) => t.income)) return v.append(h("div", { class: "card empty" }, "אין נתונים בטווח הזה"));
  const head = h("tr", {}, h("th", {}, "קטגוריה"), c.months.map((m) => h("th", { class: "num" }, mLabel(m))),
    h("th", { class: "num" }, "שינוי מהחודש הקודם"), h("th", { class: "num" }, "מול הממוצע"));
  const delta = (x, pct) => x == null ? h("td", { class: "num" }, "—")
    : h("td", { class: "num " + (x > 0 ? "delta-up" : x < 0 ? "delta-down" : "") }, (x > 0 ? "▲ " : x < 0 ? "▼ " : "") + (pct ? Math.abs(x) + "%" : ILS(Math.abs(x))));
  const rows = c.categories.map((r) => h("tr", {},
    h("td", {}, h("span", { class: "dot", style: `background:${r.color}` }), r.name),
    r.values.map((x) => h("td", { class: "num" }, x ? ILS(x) : "—")),
    delta(r.change_vs_prev), delta(r.change_vs_avg_pct, true)));
  const tot = (label, key, cls) => h("tr", {}, h("th", {}, label), c.totals.map((t) => h("th", { class: "num " + (cls ? (t[key] >= 0 ? "pos" : "neg") : "") }, ILS(t[key]))), h("th"), h("th"));
  v.append(h("div", { class: "card" }, h("h2", {}, "השוואה בין חודשים"),
    h("div", { style: "overflow-x:auto" }, h("table", {}, h("thead", {}, head), h("tbody", {}, rows),
      h("tfoot", {}, tot('סה"כ הוצאות', "expenses"), tot("הכנסות", "income"), tot("מאזן", "balance", true))))),
    chart(c));
}
function chart(c) {   // stacked bars of expenses per month (SVG)
  const W = 640, H = 220, pad = 30, bw = (W - pad * 2) / c.months.length * 0.6;
  const max = Math.max(1, ...c.totals.map((t) => t.expenses));
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H + 24}`); svg.style.width = "100%";
  const NS = (t, a) => { const e = document.createElementNS(svg.namespaceURI, t); for (const k in a) e.setAttribute(k, a[k]); return e; };
  c.months.forEach((m, i) => {
    const x = pad + i * ((W - pad * 2) / c.months.length) + bw * 0.33; let y = H;
    c.categories.forEach((cat) => {
      const hgt = (cat.values[i] / max) * (H - 10); if (!hgt) return;
      y -= hgt; const r = NS("rect", { x, y, width: bw, height: hgt, fill: cat.color });
      const t = NS("title", {}); t.textContent = `${cat.name}: ${ILS(cat.values[i])}`; r.append(t); svg.append(r);
    });
    const lbl = NS("text", { x: x + bw / 2, y: H + 16, "text-anchor": "middle", "font-size": 12, fill: "#667085" });
    lbl.textContent = mLabel(m); svg.append(lbl);
  });
  return h("div", { class: "card" }, h("h2", {}, "הוצאות לפי חודש"), svg);
}

// ---------------- list ----------------
$("#listMonth").value = thisMonth();
$("#listMonth").addEventListener("change", renderList);
async function renderList() {
  const rows = await api("/receipts?month=" + $("#listMonth").value);
  const v = $("#listView"); v.replaceChildren();
  if (!rows.length) return v.append(h("div", { class: "card empty" }, "אין רשומות בחודש הזה"));
  v.append(h("div", { class: "card" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "תאריך"), h("th", {}, "בית עסק / מקור"), h("th", {}, "פריטים"), h("th", {}, "מטרה"), h("th", { class: "num" }, "סכום"), h("th"))),
    h("tbody", {}, rows.map((r) => h("tr", { class: "receipt-row" },
      h("td", {}, r.date), h("td", {}, (r.kind === "income" ? "⬇ " : "") + (r.merchant || "—")),
      h("td", { class: "small" }, r.items.map((i) => i.description).slice(0, 4).join(", ") + (r.items.length > 4 ? "…" : "")),
      h("td", {}, r.purpose || ""),
      h("td", { class: "num " + (r.kind === "income" ? "pos" : "") }, ILS(r.total ?? r.items_total)),
      h("td", {}, h("button", { class: "btn small", onclick: () => { showTab("add"); review(r); } }, "עריכה"),
        h("button", { class: "btn small ghost danger", onclick: async () => { if (confirm("למחוק?")) { await api("/receipts/" + r.id, { method: "DELETE" }); renderList(); } } }, "מחיקה"))))))));
}

// ---------------- categories ----------------
async function renderCats() {
  const all = await api("/categories?include_disabled=true");
  const v = $("#catsView"); v.replaceChildren();
  const save = async (data) => { await post("/categories", data); await loadCats(); };
  for (const c of all) {
    const chips = (field, label) => {
      const wrap = h("div", { class: "chips" });
      const draw = () => { wrap.replaceChildren(...c[field].map((k, i) => h("span", { class: "chip" }, k,
        h("button", { title: "הסרה", onclick: async () => { c[field].splice(i, 1); await save({ id: c.id, [field]: c[field] }); draw(); } }, "×"))),
        h("input", { placeholder: "+ הוספה", style: "width:110px;padding:2px 8px", onkeydown: async (e) => {
          if (e.key === "Enter" && e.target.value.trim()) { c[field].push(e.target.value.trim()); await save({ id: c.id, [field]: c[field] }); draw(); } } })); };
      draw();
      return [h("div", { class: "sub" }, label), wrap];
    };
    const parentSel = h("select", { onchange: (e) => save({ id: c.id, parent: e.target.value || null }) },
      h("option", { value: "" }, "קטגוריה ראשית"),
      all.filter((x) => x.id !== c.id && !x.parent).map((x) => h("option", { value: x.id }, "תת-קטגוריה של " + x.name)));
    parentSel.value = c.parent || "";
    v.append(h("div", { class: "cat", style: c.enabled ? "" : "opacity:.5" },
      h("div", { class: "cat-head" },
        h("input", { type: "color", value: c.color, onchange: (e) => save({ id: c.id, color: e.target.value }) }),
        h("input", { type: "text", value: c.name, onchange: (e) => save({ id: c.id, name: e.target.value }) }),
        c.id === "other" ? null : parentSel,
        h("label", { class: "small" }, h("input", { type: "checkbox", checked: c.enabled, onchange: (e) => save({ id: c.id, enabled: e.target.checked }).then(renderCats) }), " פעילה"),
        c.id === "other" ? null : h("button", { class: "btn small ghost danger", onclick: async () => {
          if (confirm(`למחוק את "${c.name}"? הפריטים שלה יעברו ל"אחר".`)) { await api("/categories/" + c.id, { method: "DELETE" }); await loadCats(); renderCats(); } } }, "מחיקה")),
      chips("keywords", "מילות מפתח (בשם הפריט)"), chips("merchants", "בתי עסק")));
  }
}
$("#addCat").addEventListener("click", async () => {
  const name = prompt("שם הקטגוריה החדשה:"); if (!name) return;
  await post("/categories", { name }); await loadCats(); renderCats();
});
$("#resetCats").addEventListener("click", async () => {
  if (!confirm("לבטל את כל השינויים בקטגוריות ולחזור לברירות המחדל?")) return;
  await post("/categories/reset", {}); await loadCats(); renderCats();
});

loadCats();
