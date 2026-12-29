// ================= dialog: confirm a yellow face / official duty =================
let markCtx = null;
function openDialog(mode, s) {
  markCtx = { mode, s };
  const face = mode === 'face';
  $('markTitle').textContent = face ? 'Confirm unidentified face' : 'Official duty: ' + s.name;
  $('markIntro').textContent = face
    ? s.name + '. Choose who this is and write why you are sure (for example: face covered, seen sitting in class).'
    : 'Record that this student is away on approved work. A reason and a proof are required.';
  $('rowStudent').classList.toggle('hidden', !face);
  $('rowCategory').classList.toggle('hidden', face);
  if (face) {                                              // candidates = students of the class still marked absent
    const cands = lastLists.absent || [];
    $('markStudent').replaceChildren(...(cands.length ? cands.map(c => new Option(c.name + ' (' + c.prn + ')', c.prn))
                                                      : [new Option('Nobody is left in the red list', '')]));
    if (cands.some(c => c.prn === s.closest_prn)) $('markStudent').value = s.closest_prn;   // pre-select the closest match
  }
  $('rowProof').classList.toggle('hidden', face);
  $('markProof').value = '';
  $('markReason').value = ''; $('markError').textContent = '';
  $('markDialog').showModal();
}
$('markCancel').addEventListener('click', () => $('markDialog').close());
$('markForm').addEventListener('submit', async e => {
  e.preventDefault();
  const { mode, s } = markCtx, by = $('facultySel').value;
  const reason = $('markReason').value.trim().replace(/\s+/g, ' '), fail = m => { $('markError').textContent = m; };
  if (!by) return fail('Select the faculty in Class details first: the confirmation is recorded in their name.');
  if (reason.length < 10) return fail('Write a proper reason (at least 10 characters).');
  $('markSubmit').disabled = true;
  try {
    if (mode === 'face') {
      if (!$('markStudent').value) return fail('Choose the student.');
      await postJSON(URLS.confirmFace, { face_uid: s.uid, prn: $('markStudent').value, reason, by });
    } else {
      const file = $('markProof').files[0];
      if (!file) return fail('Attach the proof (permission letter / certificate).');
      if (file.size > 5 * 1024 * 1024) return fail('The proof is larger than 5 MB.');
      const fd = new FormData();
      Object.entries({ prn: s.prn, category: $('markCategory').value, reason, by }).forEach(([k, v]) => fd.append(k, v));
      fd.append('proof', file);
      const res = await fetch(URLS.od, { method: 'POST', body: fd }), d = await res.json();
      if (!res.ok) throw new Error(d.error || 'Request failed');
      applyState(d);
    }
    $('markDialog').close();
  } catch (err) { fail(err.message); }
  finally { $('markSubmit').disabled = false; }
});

const fmtDuration = sec => { const m = Math.max(0, Math.floor(sec / 60)); return Math.floor(m / 60) + ' h ' + (m % 60) + ' min'; };

function renderPhotos(photos) {
  $('photosCard').classList.toggle('hidden', !photos.length);
  $('photoList').replaceChildren(...photos.map(p => {
    const li = el('li', 'neumorphic-inset px-3 py-2 text-sm');
    li.append(el('p', 'font-semibold text-slate-800', `Photo ${p.capture} · ${p.time}`),
              el('p', 'text-xs text-slate-500', 'Deleted automatically in ' + fmtDuration(p.expires_in)));
    const links = el('p', 'mt-1 space-x-4');
    [['Marked photo', p.marked], ['Original', p.original]].forEach(([label, url]) => {
      if (!url) return;
      const a = el('a', 'font-semibold text-brand underline', label); a.href = url; a.target = '_blank'; a.rel = 'noopener'; links.append(a);
    });
    li.append(links);
    return li;
  }));
}

// Excel download is only possible once something has been scanned
function setExport(on) {
  $('exportBtn').classList.toggle('opacity-50', !on);
  $('exportBtn').classList.toggle('pointer-events-none', !on);
  $('exportBtn').setAttribute('aria-disabled', !on);
}

// One function redraws everything the server sends back: {lists, photos, has_data, class_ok}
// Excel / email need a scanned photo AND a selected class (otherwise the absent list would be wrong).
function applyState(d) {
  renderClass(d.lists, d.has_data, d.class_ok, d.class_size); renderPhotos(d.photos); setExport(d.has_data && d.class_ok);
  $('classInfo').classList.toggle('hidden', !(d.class_ok && d.class_size));              // pill in the header: "33 students"
  $('classInfo').textContent = d.class_size + ' student' + (d.class_size === 1 ? '' : 's');
  $('classWarn').classList.toggle('hidden', !(d.class_ok && !d.class_size));
  $('classWarn').textContent = 'No student in the student list matches this class. Check the Dept / Year / Division / Batch columns (or data/class_map.csv).';
}

