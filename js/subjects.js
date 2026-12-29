// ================= faculty / subject =================
const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
function fillEmailFromFaculty() {
  const o = $('facultySel').selectedOptions[0];
  $('emailTo').value = (o && o.dataset.email) || '';      // auto-filled, never locked
}
$('facultySel').addEventListener('change', () => { store.set('va_faculty', $('facultySel').value); fillEmailFromFaculty(); });
const subjectName = () => $('subjectSel').value;
function renderSubjects(select) {
  const sel = $('subjectSel');
  sel.replaceChildren(...(SUBJECTS.length ? SUBJECTS.map(n => new Option(n, n)) : [new Option('No subjects yet', '')]));
  if (SUBJECTS.includes(select)) sel.value = select;
}
$('subjectSel').addEventListener('change', () => store.set('va_subject', $('subjectSel').value));
