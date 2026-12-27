// Tells when there is a newer version, and installs it when the user asks. The work is saved first, and the page
// comes back by itself in the new version.
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

async function checkUpdate(again) {
  const note = $("#updateNote"), bar = $("#updateBar");
  if (again) note.textContent = "בודק...";
  let r = { ok: false };
  try { r = await (await fetch(`/api/update${again ? "?again=1" : ""}`)).json(); } catch { /* told below */ }
  note.textContent = !again ? "" : !r.ok ? "אי אפשר לבדוק עכשיו. בדקו את החיבור לאינטרנט." : r.newer ? "" : "זו הגרסה האחרונה.";
  bar.hidden = !r.newer;
  if (!r.newer) return;
  bar.innerHTML = `<span id="updateText">יש גרסה חדשה של הכלי: <bdi>${esc(r.latest)}</bdi>. הנתונים שהזנתם יישמרו.</span>
    <a href="https://github.com/RefaelGamliel/Tax-refund-helper/releases/latest" target="_blank" rel="noopener noreferrer">לדף ההורדה</a>
    ${r.can_install ? '<button type="button" class="btn primary" id="updateNow">עדכון עכשיו</button>' : ""}
    <button type="button" class="btn" id="updateLater">לא עכשיו</button>`;
  $("#updateLater").onclick = () => { bar.hidden = true; };
  if (r.can_install) $("#updateNow").onclick = () => installUpdate(r.latest);
}

async function installUpdate(latest) {
  const text = $("#updateText");
  const failed = () => { text.textContent = "העדכון לא הצליח, והגרסה הנוכחית ממשיכה לעבוד. אפשר לנסות שוב."; $("#updateNow").disabled = false; };
  $("#updateNow").disabled = true;
  $("#updateLater").hidden = true;
  text.textContent = "מוריד את הגרסה החדשה...";
  try {
    if (!(await (await fetch("/api/update/install", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json()).started) return failed();
  } catch { return failed(); }
  for (let gone = 0, waited = 0; waited < 600; waited++) {
    await pause(1000);
    try {
      const s = await (await fetch("/api/update/status")).json();
      if (s.version === latest) return location.reload();
      if (s.status === "failed") return failed();
      if (gone > 90) break;                       // it came back, but not in the new version
      text.textContent = s.status === "ready" ? "מתקין. הכלי ייסגר לרגע ויחזור לבד..." : `מוריד את הגרסה החדשה: ${s.percent}%`;
      if (gone) gone++;
    } catch {
      gone++;
      text.textContent = "מתקין. הדף יחזור לבד בעוד רגע...";
      if (gone > 180) break;
    }
  }
  text.textContent = "העדכון לא הסתיים. פתחו את הכלי מחדש מקיצור הדרך. הנתונים שמורים בדפדפן.";
}

$("#checkUpdate").onclick = () => checkUpdate(true);
ready.then(() => { $("#appVersion").textContent = state.meta.version; checkUpdate(false); });
