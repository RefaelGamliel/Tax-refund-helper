// Keeps the user's work in this browser, on this computer, so that a refresh does not lose it.
// Everything goes to the browser's own storage (IndexedDB); nothing is sent anywhere.
// Passwords of protected files are never kept.
"use strict";

const storage = (() => {
  const VERSION = 1;
  const FORMS = ["#personalForm", "#spouseForm", "#bankForm"];
  const KEPT = ["step", "employers", "receipts", "year", "yearTouched", "credits", "amounts", "autoAmounts", "children", "autoId", "sim"];
  const channel = "BroadcastChannel" in window ? new BroadcastChannel("form135") : null;
  let db = null, last = "", stopped = false, saving = Promise.resolve();

  const done = (request) => new Promise((resolve, reject) => { request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
  const finished = (tx) => new Promise((resolve, reject) => { tx.oncomplete = resolve; tx.onerror = tx.onabort = () => reject(tx.error); });

  async function open() {
    const request = indexedDB.open("form135", 1);
    request.onupgradeneeded = () => { request.result.createObjectStore("session"); request.result.createObjectStore("files"); };
    db = await done(request);
  }

  const fileKey = (d) => d.hash || `${d.id}-${d.name}`;

  // Everything but the files, as text, so it is easy to tell whether something changed
  function snapshot() {
    const out = Object.fromEntries(KEPT.map((k) => [k, state[k]]));
    out.docs = state.docs.map(({ file, password, ...d }) => d);
    out.checks = [...state.checks];
    out.renamed = { ...(state.renamed || {}) };
    out.signatures = { ...(state.signatures || {}) };
    const forms = Object.fromEntries(FORMS.map((f) => [f, Object.fromEntries([...$(f).elements].filter((i) => i.name).map((i) => [i.name, i.value]))]));
    return JSON.stringify({ version: VERSION, nextId, childrenUsed, signDate: $("#signDate")?.value, forms, state: out });
  }

  async function write(text) {
    const wanted = new Map(state.docs.filter((d) => d.file).map((d) => [fileKey(d), d]));
    const stored = new Set(await done(db.transaction("files").objectStore("files").getAllKeys()));
    const fresh = [];
    for (const [key, d] of wanted) {
      if (stored.has(key)) continue;
      try { fresh.push([key, { name: d.file.name, type: d.file.type, data: await d.file.arrayBuffer() }]); }
      catch { /* the file was moved or changed on the disk: keep what was read from it */ }
    }
    if (stopped) return;
    const tx = db.transaction(["session", "files"], "readwrite");
    const files = tx.objectStore("files");
    for (const [key, value] of fresh) files.put(value, key);
    for (const key of stored) if (!wanted.has(key)) files.delete(key);
    tx.objectStore("session").put(text, "current");
    await finished(tx);
  }

  // One save at a time, in order
  function save() {
    saving = saving.then(async () => {
      const text = snapshot();
      if (stopped || text === last) return;
      await write(text);
      last = text;
      note("");
    }).catch((e) => { console.error(e); note("השמירה במחשב נכשלה. רענון של הדף ימחק את מה שהוזן."); });
    return saving;
  }

  async function restore() {
    const text = await done(db.transaction("session").objectStore("session").get("current"));
    if (!text) return false;
    const saved = JSON.parse(text);
    if (saved.version !== VERSION) return false;
    const { docs, checks, renamed, signatures, ...rest } = saved.state;
    const files = db.transaction("files").objectStore("files");
    const kept = await Promise.all(docs.map((d) => done(files.get(fileKey(d)))));
    Object.assign(state, rest, { signatures, checks: new Set(checks), renamed: Object.assign(Object.create(null), renamed) });
    state.docs = docs.map((d, i) => ({ ...d, file: kept[i] && new File([kept[i].data], kept[i].name, { type: kept[i].type }) }));
    nextId = saved.nextId;
    childrenUsed = saved.childrenUsed;
    for (const [form, values] of Object.entries(saved.forms))
      for (const [name, value] of Object.entries(values)) if ($(form).elements[name]) $(form).elements[name].value = value;
    if (saved.signDate !== undefined) $("#signDate").value = saved.signDate;
    $("#spouseSection").hidden = !isMarried();
    renderYear();
    syncChecks();
    go(state.step);
    // files that were still being read when the page closed
    for (const d of state.docs.filter((d) => d.status === "loading")) d.file ? sendDoc(d) : removeDoc(d.id);
    return true;
  }

  async function clear() {
    stopped = true;
    await saving;
    const tx = db.transaction(["session", "files"], "readwrite");
    tx.objectStore("session").clear();
    tx.objectStore("files").clear();
    await finished(tx);
    channel?.postMessage("cleared");
    sessionStorage.setItem("cleared", "1");
    location.reload();
  }

  function note(text) { if ($("#saveNote")) $("#saveNote").textContent = text; }

  async function start() {
    if (typeof ready === "undefined") {       // added by hand to a page that was opened before there was saving
      await open();
      await save();
      if (last) alert("נשמר. עכשיו אפשר לרענן את הדף, והכול יחזור.");
      else alert("השמירה נכשלה. אל תרעננו את הדף.");
      return;
    }
    await ready;
    try {
      await open();
      if (await restore()) note("הנתונים מהפעם הקודמת שוחזרו.");
    } catch (e) {
      console.error(e);
      return note("אי אפשר לשמור או לשחזר נתונים בדפדפן הזה. רענון של הדף ימחק את מה שהוזן.");
    }
    last = snapshot();
    if (channel) channel.onmessage = () => { stopped = true; location.reload(); };     // deleted in another tab
    if (sessionStorage.getItem("cleared")) note("כל הנתונים נמחקו מהדפדפן.");
    sessionStorage.removeItem("cleared");
    $("#clearAll").hidden = $("#cleanupCard").hidden = false;
    $("#clearAll").onclick = $("#clearDone").onclick = () => { if (confirm("למחוק את כל המסמכים, הפרטים והחתימות שנשמרו בדפדפן הזה? אי אפשר לבטל.")) clear(); };
    setInterval(save, 1500);
    document.addEventListener("visibilitychange", save);
    window.addEventListener("pagehide", save);
    window.addEventListener("beforeunload", (e) => { if (!stopped && snapshot() !== last) { save(); e.preventDefault(); } });
  }

  return { started: start(), save };
})();
