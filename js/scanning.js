// ================= scanning =================
// Send ONE image to the server, then redraw everything from its answer.
// `save` = ask the server to keep the photo for 24 h (only when the switch is on AND the scan was manual).
async function recognize(blob, name, hold, solid, save) {
  const fd = new FormData();
  fd.append('frame', blob, name);
  fd.append('save_photo', save ? '1' : '0');
  const res = await fetch(URLS.recognize, { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || 'Request failed');
  drawAnnotated(data.annotated, hold, solid);
  applyState(data);
  $('scanInfo').textContent = 'Faces detected in the last scan: ' + data.faces + (data.warning ? ' · ' + data.warning : '');
}

function lock(on) {
  busy = on;
  $('scanBtn').disabled = on || !video.videoWidth;
  $('uploadBtn').disabled = on;
}

// manual = true for the "Scan now" button; false for auto-scan ticks (those are never saved)
async function scan(manual) {
  if (busy || !video.videoWidth) return;
  lock(true); setStatus('busy', 'Scanning…');
  try {
    grab.width = video.videoWidth; grab.height = video.videoHeight;
    const g = grab.getContext('2d');
    g.save();
    if (mirrored) { g.translate(grab.width, 0); g.scale(-1, 1); }   // send the frame exactly as the preview shows it
    g.drawImage(video, 0, 0); g.restore();
    const blob = await new Promise(r => grab.toBlob(r, 'image/jpeg', 0.9));
    await recognize(blob, 'frame.jpg', 2200, false, manual && $('savePhoto').checked);
    setStatus('ready', 'Ready');
  } catch (e) { setStatus('error', 'Error - ' + e.message); }
  lock(false);
}

async function uploadFiles(files) {
  if (busy || !files.length) return;
  lock(true); setStatus('busy', 'Scanning…');
  try {
    for (let i = 0; i < files.length; i++)
      await recognize(files[i], files[i].name, i === files.length - 1 ? 6000 : 1500, true, $('savePhoto').checked);
    setStatus('ready', 'Ready');
  } catch (e) { setStatus('error', 'Error - ' + e.message); }
  lock(false);
}

// Show the annotated photo (boxes drawn by the server) on top of the video for `hold` ms.
function drawAnnotated(src, hold = 2200, solid = false) {
  const img = new Image();
  img.onload = () => {
    overlay.width = img.width; overlay.height = img.height;
    overlay.classList.toggle('bg-slate-900', solid);   // uploaded photos get a solid backdrop instead of the live video
    ctx.clearRect(0, 0, overlay.width, overlay.height); ctx.drawImage(img, 0, 0);
    clearTimeout(clearTimer);
    clearTimer = setTimeout(() => { ctx.clearRect(0, 0, overlay.width, overlay.height); overlay.classList.remove('bg-slate-900'); }, hold);
  };
  img.src = src;
}

