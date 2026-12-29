// ================= controls =================
$('rotateBtn').addEventListener('click', rotateCamera);
$('scanBtn').addEventListener('click', () => scan(true));
$('uploadBtn').addEventListener('click', () => $('fileInput').click());
$('fileInput').addEventListener('change', e => { const f = [...e.target.files]; e.target.value = ''; uploadFiles(f); });
$('autoBtn').addEventListener('click', () => {
  auto = !auto; $('autoBtn').textContent = 'Auto-scan: ' + (auto ? 'On' : 'Off'); $('autoBtn').setAttribute('aria-pressed', auto);
  clearInterval(timer); if (auto) { scan(false); timer = setInterval(() => scan(false), 2500); }
});
$('clearBtn').addEventListener('click', async () => {
  const res = await fetch(URLS.clear, { method: 'POST' });
  ctx.clearRect(0, 0, overlay.width, overlay.height); overlay.classList.remove('bg-slate-900');
  applyState(await res.json());
  $('scanInfo').textContent = 'Faces detected in the last scan: 0';
});
$('deletePhotosBtn').addEventListener('click', async () => {
  if (!confirm('Delete all saved class photos now?')) return;
  const res = await fetch(URLS.deletePhotos, { method: 'POST' });
  applyState(await res.json());
});
// Put the chosen subject / faculty into the Excel header at the moment of download
$('exportBtn').addEventListener('click', () => {
  $('exportBtn').href = URLS.xlsx + '?' + new URLSearchParams({ faculty: $('facultySel').value, subject: subjectName() });
});
$('emailBtn').addEventListener('click', async () => {
  const msg = $('emailMsg'), btn = $('emailBtn');
  msg.className = 'text-sm mt-2 text-slate-500'; msg.textContent = 'Sending…'; btn.disabled = true;
  try {
    const res = await fetch(URLS.email, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ recipient: $('emailTo').value, faculty: $('facultySel').value, subject: subjectName() }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    msg.className = 'text-sm mt-2 text-green-600'; msg.textContent = 'Report sent to ' + $('emailTo').value;
  } catch (e) { msg.className = 'text-sm mt-2 text-red-600'; msg.textContent = e.message; }
  btn.disabled = false;
});


$('saveBtn').addEventListener('click', async () => {
  const msg = $('saveMsg'), btn = $('saveBtn');
  if (!confirm('Save and finalize this attendance? Unconfirmed students are marked absent.')) return;
  btn.disabled = true; msg.textContent = 'Saving…';
  try {
    const res = await fetch('/api/save_attendance', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ faculty: $('facultySel').value, subject: subjectName() }) });
    const d = await res.json();
    if (!res.ok) throw new Error(d.error);
    msg.textContent = `Saved: ${d.present} present, ${d.absent} absent, ${d.visitors} from other classes.`;
    if (EMBED) DASHBOARD_ORIGINS.forEach(o => window.parent.postMessage({ type: 'va:saved' }, o));
  } catch (e) { msg.textContent = e.message; }
  btn.disabled = false;
});
