// A signature drawn in the page with a mouse, a finger or a pen. The drawing takes the same way as a photo of a
// signature: the local server cleans and crops it, and it is kept only in this browser.
const pad = { strokes: [], drawing: null, save: null };
const INK = "#16245f", INK_WIDTH = 3.2;
const padCanvas = $("#signPad");

function drawStrokes(canvas, scale) {
  const c = canvas.getContext("2d");
  c.setTransform(scale, 0, 0, scale, 0, 0);
  c.fillStyle = "#fff";
  c.fillRect(0, 0, canvas.width / scale, canvas.height / scale);
  Object.assign(c, { strokeStyle: INK, fillStyle: INK, lineWidth: INK_WIDTH, lineCap: "round", lineJoin: "round" });
  for (const points of pad.strokes) {
    c.beginPath();
    if (points.length === 1) { c.arc(points[0][0], points[0][1], INK_WIDTH / 2, 0, 7); c.fill(); continue; }
    c.moveTo(...points[0]);
    for (let i = 1; i < points.length - 1; i++)      // a curve through the middles: no corners in a quick movement
      c.quadraticCurveTo(...points[i], (points[i][0] + points[i + 1][0]) / 2, (points[i][1] + points[i + 1][1]) / 2);
    c.lineTo(...points.at(-1));
    c.stroke();
  }
}

function showPad() {
  const scale = window.devicePixelRatio || 1;
  const [width, height] = [Math.round(padCanvas.clientWidth * scale), Math.round(padCanvas.clientHeight * scale)];
  if (padCanvas.width !== width || padCanvas.height !== height) Object.assign(padCanvas, { width, height });
  drawStrokes(padCanvas, scale);
  $("#signSave").disabled = $("#signUndo").disabled = $("#signClear").disabled = !pad.strokes.length;
}

// save(file) resolves when the signature was accepted, and otherwise throws what to tell the user
function openPad(title, save) {
  Object.assign(pad, { strokes: [], drawing: null, save });
  $("#signTitle").textContent = title;
  $("#signError").textContent = "";
  $("#signDialog").showModal();
  showPad();
}

const padPoint = (e) => { const r = padCanvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
padCanvas.onpointerdown = (e) => {
  if (e.button || pad.drawing !== null) return;
  e.preventDefault();
  padCanvas.setPointerCapture(e.pointerId);
  pad.drawing = e.pointerId;
  pad.strokes.push([padPoint(e)]);
  $("#signError").textContent = "";
  showPad();
};
padCanvas.onpointermove = (e) => {
  if (pad.drawing !== e.pointerId) return;
  const moves = e.getCoalescedEvents?.() || [];
  pad.strokes.at(-1).push(...(moves.length ? moves : [e]).map(padPoint));
  showPad();
};
padCanvas.onpointerup = padCanvas.onpointercancel = (e) => { if (pad.drawing === e.pointerId) pad.drawing = null; };
addEventListener("resize", () => { if ($("#signDialog").open) showPad(); });

$("#signUndo").onclick = () => { pad.strokes.pop(); showPad(); };
$("#signClear").onclick = () => { pad.strokes = []; showPad(); };
$("#signCancel").onclick = () => $("#signDialog").close();
$("#signSave").onclick = async () => {
  const sheet = document.createElement("canvas");
  const scale = Math.min(3, 1600 / padCanvas.clientWidth);
  Object.assign(sheet, { width: Math.round(padCanvas.clientWidth * scale), height: Math.round(padCanvas.clientHeight * scale) });
  drawStrokes(sheet, scale);
  const image = await new Promise((done) => sheet.toBlob(done, "image/png"));
  $("#signSave").disabled = true;
  try {
    await pad.save(new File([image], "signature.png", { type: "image/png" }));
    $("#signDialog").close();
  } catch (err) {
    $("#signError").textContent = err instanceof TypeError ? "אין חיבור לכלי" : err.message;
    $("#signSave").disabled = false;
  }
};
$("#signDialog").onclose = () => { pad.strokes = []; };
