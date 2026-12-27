// Date fields that look the same in every browser. A native date field shows its hint in the browser's own language
// (Chrome in Hebrew mixes Hebrew letters into it). The native field stays the source of the value, for the
// forms and for the calendar, and beside it stands a plain field to type in.
const isoToText = (iso) => (/^\d{4}-\d\d-\d\d$/.test(iso) ? iso.split("-").reverse().join("/") : "");

// "1/2/2020", "01.02.20" or "01022020" -> "2020-02-01"; empty when it is not a real date
function textToIso(text) {
  const m = text.trim().match(/^(\d{1,2})[./\s-](\d{1,2})[./\s-](\d{4}|\d{2})$/) || text.trim().match(/^(\d\d)(\d\d)(\d{4})$/);
  if (!m) return "";
  const [day, month] = [Number(m[1]), Number(m[2])];
  const now = new Date().getFullYear();
  const year = m[3].length === 4 ? Number(m[3]) : 2000 + Number(m[3]) <= now ? 2000 + Number(m[3]) : 1900 + Number(m[3]);
  const date = new Date(year, month - 1, day);
  if (year < 1900 || date.getMonth() !== month - 1 || date.getDate() !== day) return "";
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function enhanceDate(native) {
  if (native.dataset.enhanced) return;
  native.dataset.enhanced = "1";
  const focused = document.activeElement === native;
  const box = document.createElement("span");
  box.className = "date-field";
  box.innerHTML = `<input type="text" inputmode="numeric" dir="ltr" maxlength="10" placeholder="DD/MM/YYYY" autocomplete="off">
    <button type="button" title="בחירה מלוח שנה" aria-label="בחירה מלוח שנה">📅</button>`;
  const [text, button] = box.children;
  if (native.getAttribute("aria-label")) text.setAttribute("aria-label", native.getAttribute("aria-label"));
  if (native.name) text.dataset.for = native.name;
  native.replaceWith(box);
  box.append(native);
  native.tabIndex = -1;
  native.setAttribute("aria-hidden", "true");

  const { get, set } = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
  const show = () => { text.value = isoToText(get.call(native)); text.classList.remove("invalid"); };
  Object.defineProperty(native, "value", { get: () => get.call(native), set: (v) => { set.call(native, v); show(); }, configurable: true });
  native.focus = () => text.focus();
  show();

  const tell = (type) => native.dispatchEvent(new Event(type, { bubbles: true }));
  text.addEventListener("input", (e) => {
    e.stopPropagation();                          // only the native field has a name and a value for the page
    if (/^\d+$/.test(e.data || "") && text.selectionStart === text.value.length && /^(\d\d|\d{1,2}\/\d\d)$/.test(text.value)) text.value += "/";
    const iso = textToIso(text.value);
    if (!text.value || iso) text.classList.remove("invalid");
    // a two-digit year may be the beginning of a longer one, so it counts only when the user leaves the field
    const ready = /\d{4}$/.test(text.value) ? iso : "";
    if (ready !== get.call(native)) { set.call(native, ready); tell("input"); }
  });
  text.addEventListener("change", (e) => {
    e.stopPropagation();
    const typed = text.value.trim();
    set.call(native, textToIso(typed));
    if (get.call(native) || !typed) show(); else text.classList.add("invalid");
    tell("input");
    tell("change");
  });
  native.addEventListener("input", (e) => { if (e.isTrusted) show(); });      // chosen in the calendar
  button.onclick = () => { try { native.showPicker(); } catch { text.focus(); } };
  if (focused) text.focus();
}

const enhanceDates = (root) => root.querySelectorAll?.('input[type="date"]:not([data-enhanced])').forEach(enhanceDate);
enhanceDates(document);
new MutationObserver((changes) => { for (const c of changes) for (const node of c.addedNodes) enhanceDates(node); })
  .observe(document.body, { childList: true, subtree: true });
