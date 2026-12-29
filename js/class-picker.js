// ================= class: Dept -> Year -> Division -> Batch (each list depends on the one before) =================
// Fill a <select>. If there is exactly one real choice it is picked automatically.
function fill(sel, values, placeholder, label = v => v) {
  sel.replaceChildren(new Option(placeholder, ''), ...values.map(v => new Option(label(v), v)));
  if (values.length === 1) sel.value = values[0];
  sel.disabled = values.length === 0;
}
const years = () => (TREE[$('deptSel').value] || { years: {} }).years;
function refreshYears() { fill($('yearSel'), Object.keys(years()), 'Select'); refreshDivisions(); }
function refreshDivisions() {
  const y = years()[$('yearSel').value];
  fill($('divSel'), y ? Object.keys(y.divisions) : [], 'Select'); refreshBatches();
}
// Theory = whole division: the batch box is locked to "Whole division". Lab = one batch must be picked.
let kind = 'theory';
function refreshBatches() {
  const y = years()[$('yearSel').value], v = y && y.divisions[$('divSel').value];
  if (kind === 'theory') {
    $('batchSel').replaceChildren(new Option('Whole division', 'ALL'));
    $('batchSel').disabled = true;
  } else fill($('batchSel'), v || [], 'Select');
}
function setKind(k) {                                       // style the Theory / Lab switch and adapt the batch box
  kind = k;
  [['sessTheory', 'theory'], ['sessLab', 'lab']].forEach(([id, name]) => {
    const on = name === k, b = $(id);
    b.setAttribute('aria-pressed', on);
    b.classList.toggle('bg-brand', on); b.classList.toggle('text-white', on); b.classList.toggle('shadow', on);
    b.classList.toggle('text-brand-dark', !on);
  });
  $('sessionHint').textContent = k === 'theory' ? 'Theory: the whole division sits together.' : 'Lab: only the selected batch of the division sits together.';
  refreshBatches();
}
// Tell the server which class this is; it answers with the lists redrawn for that class
async function sendClass() {
  const pick = { dept: $('deptSel').value, year: $('yearSel').value, division: $('divSel').value,
                 batch: kind === 'lab' ? $('batchSel').value : 'ALL', kind };
  Object.entries(pick).forEach(([k, v]) => { if (!(k === 'batch' && kind === 'theory')) store.set('va_' + k, v); });
  const res = await fetch(URLS.setClass, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(pick) });
  applyState(await res.json());
}
$('deptSel').addEventListener('change', () => { refreshYears(); sendClass(); });
$('yearSel').addEventListener('change', () => { refreshDivisions(); sendClass(); });
$('divSel').addEventListener('change', () => { refreshBatches(); sendClass(); });
$('batchSel').addEventListener('change', sendClass);
$('sessionSwitch').addEventListener('click', e => {
  const b = e.target.closest('button[data-kind]');
  if (b && b.dataset.kind !== kind) { setKind(b.dataset.kind); sendClass(); }
});

const has = (sel, v) => v && [...sel.options].some(o => o.value === v);
(() => {                                                   // restore the last choices on this device
  const f = store.get('va_faculty'), sub = store.get('va_subject');
  if (has($('facultySel'), f)) { $('facultySel').value = f; fillEmailFromFaculty(); }
  renderSubjects(sub);
  fill($('deptSel'), Object.keys(TREE), 'Select', c => c);        // short codes: CSE, CSE(AIML), EnTC ...
  [...$('deptSel').options].forEach(o => { if (TREE[o.value]) o.title = TREE[o.value].name; });   // full name on hover
  const d = store.get('va_dept'), y = store.get('va_year'), v = store.get('va_division'), b = store.get('va_batch');
  kind = store.get('va_kind') === 'lab' ? 'lab' : 'theory';
  if (has($('deptSel'), d)) $('deptSel').value = d;
  refreshYears();
  if (has($('yearSel'), y)) { $('yearSel').value = y; refreshDivisions(); }
  if (has($('divSel'), v)) { $('divSel').value = v; refreshBatches(); }
  setKind(kind);                                          // styles the switch and rebuilds the batch box
  if (kind === 'lab' && has($('batchSel'), b)) $('batchSel').value = b;
})();

// Choosing a subject that was added with its class fills in the faculty and the class for you
function applySubject(s) {
  if (has($('facultySel'), s.faculty)) { $('facultySel').value = s.faculty; store.set('va_faculty', s.faculty); fillEmailFromFaculty(); }
  if (!has($('deptSel'), s.dept)) return;
  $('deptSel').value = s.dept; refreshYears();
  if (has($('yearSel'), s.year)) { $('yearSel').value = s.year; refreshDivisions(); }
  if (has($('divSel'), s.division)) $('divSel').value = s.division;
  setKind(s.kind);                                         // theory = whole division, lab = one batch
  if (s.kind === 'lab' && has($('batchSel'), s.batch)) $('batchSel').value = s.batch;
  sendClass().catch(() => {});
}

