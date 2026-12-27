// An anonymous report about a document that was not read well. The server prepares its parts from the document,
// the user chooses which of them to keep, sees exactly what is in it, and sends it with a click or saves it as a file.
const report = { doc: null, parts: [], shared: new Set() };
const REPORT_ALWAYS = "basic";                    // without it there is nothing to report
const REPORT_FIRST = ["basic", "structure", "scan"];      // the most detailed part is added only when the user chooses it
const REPORT_WHY = {
  basic: "תמיד נכלל",
  structure: "עוזר כשסכום חסר או נלקח ממקום לא נכון",
  scan: "עוזר כשמספרים נקראו לא נכון",
  map: "הכי מפורט. עוזר כשהטופס לא זוהה בכלל",
};
const REPORT_GENERAL = [["type", "סוג המסמך"], ["year", "שנת המס"], ["employer", "שם המעסיק"], ["person", "של מי המסמך"]];

// everything the user typed, so that it is hidden even when it looks like the wording of a form
function reportPrivate() {
  const typed = [...document.querySelectorAll("#personalForm input:not([type=checkbox]):not([type=radio])")].map((i) => i.value);
  return [...typed, ...state.employers.flatMap((e) => [e.employer_name, e.employee_first_name, e.employee_last_name]),
          ...state.receipts.map((r) => r.institution_name), ...state.docs.map((d) => d.payslip?.employer_name)].filter(Boolean);
}

function reportText() {
  const marked = [...document.querySelectorAll("#reportWrong select")].filter((s) => s.value).map((s) => `  ${s.dataset.key}: ${s.value}`);
  return [`marked by the user:\n${marked.join("\n") || "  nothing"}`,
          ...report.parts.filter((p) => report.shared.has(p.key)).map((p) => `== ${p.key} ==\n${p.text}`)].join("\n\n") + "\n";
}

function showReport() {
  $("#reportText").textContent = report.parts.length ? reportText() : "";
  $("#reportSave").disabled = $("#reportSend").disabled = !report.parts.length;
  $("#reportStatus").textContent = "";
}

async function openReport(doc) {
  Object.assign(report, { doc, parts: [], shared: new Set(REPORT_FIRST) });
  const fields = doc.doc_type === "form_106" ? state.meta.fields.map((f) => [f.key, `${f.he} (${f.codes.join("/")})`]) : [];
  $("#reportWrong").innerHTML = [...REPORT_GENERAL, ...fields].map(([key, he]) => `<label>${esc(he)}
    <select data-key="${key}"><option value="">תקין</option><option value="missing">חסר</option><option value="wrong">שגוי</option></select></label>`).join("");
  $("#reportParts").innerHTML = '<p class="muted"><span class="spinner"></span> מכין את הדיווח. במסמך סרוק זה יכול לקחת כחצי דקה.</p>';
  $("#reportNote").value = $("#reportReply").value = "";
  showReport();
  $("#report").showModal();
  const body = new FormData();
  body.append("file", doc.file);
  if (doc.password) body.append("password", doc.password);
  if (doc.doc_type) body.append("doc_type", doc.doc_type);
  for (const text of reportPrivate()) body.append("private", text);
  let error = "";
  let parts = [];
  try {
    const res = await fetch("/api/report", { method: "POST", body });
    const answer = await res.json();
    if (res.ok) parts = answer.parts; else error = String(answer.detail);
  } catch { error = "אין חיבור לשרת"; }
  if (report.doc !== doc || !$("#report").open) return;
  report.parts = parts;
  $("#reportParts").innerHTML = error ? `<div class="alert warn">${esc(error)}</div>` : parts.map((p) => `<label class="report-part">
    <input type="checkbox" value="${p.key}" ${report.shared.has(p.key) ? "checked" : ""} ${p.key === REPORT_ALWAYS ? "disabled" : ""}>
    <span>${esc(p.title)}<br><span class="small muted">${esc(REPORT_WHY[p.key])}</span></span></label>`).join("");
  showReport();
}

document.addEventListener("click", (e) => {
  const doc = e.target.matches?.("[data-report]") && state.docs.find((d) => d.id === Number(e.target.dataset.report));
  if (doc) openReport(doc);
});
$("#reportWrong").onchange = showReport;
$("#reportParts").onchange = (e) => {
  if (e.target.checked) report.shared.add(e.target.value); else report.shared.delete(e.target.value);
  showReport();
};
$("#reportSave").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([$("#reportText").textContent], { type: "text/plain;charset=utf-8" }));
  a.download = "tofes135-report.txt";       // not the document's name, which often holds a person's name
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  $("#reportStatus").textContent = "הקובץ נשמר בתיקיית ההורדות.";
};
async function sendMessage(text, note, replyTo) {
  try {
    const res = await fetch("/api/report/send", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, note, reply_to: replyTo }) });
    return res.ok && (await res.json()).ok;
  } catch { return false; }
}

$("#reportSend").onclick = async () => {
  const [button, status, doc] = [$("#reportSend"), $("#reportStatus"), report.doc];
  button.disabled = true;
  status.innerHTML = '<span class="spinner"></span> שולח...';
  const ok = await sendMessage($("#reportText").textContent, $("#reportNote").value, $("#reportReply").value);
  if (report.doc !== doc) return;
  button.disabled = ok;                     // the same report is not sent twice
  status.textContent = ok ? "הדיווח נשלח. תודה!" : "השליחה לא הצליחה. בדקו את החיבור לאינטרנט ונסו שוב, או שמרו את הדיווח כקובץ.";
};
$("#reportClose").onclick = () => $("#report").close();
$("#report").onclose = () => Object.assign(report, { doc: null, parts: [] });

// ---------- a general message, on the last page ----------
$("#contactText").oninput = () => {
  $("#contactSend").disabled = !$("#contactText").value.trim();
  $("#contactStatus").textContent = "";
};
$("#contactSend").onclick = async () => {
  const [button, status, text, reply] = [$("#contactSend"), $("#contactStatus"), $("#contactText"), $("#contactReply")];
  if (!reply.reportValidity()) return;
  button.disabled = text.disabled = true;           // what is being sent stays as it is until the answer
  status.innerHTML = '<span class="spinner"></span> שולח...';
  const ok = await sendMessage(`general message, version ${state.meta.version}`, text.value, reply.value);
  text.disabled = false;
  if (ok) text.value = reply.value = "";
  button.disabled = ok;
  status.textContent = ok ? "הפנייה נשלחה. תודה!" : "השליחה לא הצליחה. בדקו את החיבור לאינטרנט ונסו שוב.";
};
