// Inside the faculty dashboard (?embed=1): the lecture arrives from the dashboard, so no class form is needed
if (EMBED) {
  // Inside the dashboard: camera on the left; buttons, save and the class list on the right
  const camCard = $('camSection').firstElementChild, list = camCard.nextElementSibling;
  const side = document.createElement('div'), controls = document.createElement('div');
  side.id = 'embedSide'; side.className = 'space-y-5';
  controls.id = 'controls'; controls.className = 'neumorphic-card p-4';
  controls.append($('autoBtn').parentElement, $('savePhoto').closest('label'), $('clearBtn'), $('classWarn'));
  side.append(controls, $('rightSection'), list);
  $('pageGrid').append(side);
  for (const [id, label] of [['autoBtn', 'Auto-scan'], ['uploadBtn', 'Upload photo']]) { $(id).title = label; $(id).setAttribute('aria-label', label); }
  $('savePhoto').closest('label').title = 'Keep scanned photos for 36 hours, then delete them';
  const card = $('saveBtn').parentElement;
  [card.querySelector('h2'), $('emailTo').parentElement, $('exportBtn'), $('rightSection').lastElementChild].forEach(el => el.classList.add('embed-hide'));
  new ResizeObserver(() => window.parent.postMessage({ type: 'va:height', height: Math.ceil($('pageGrid').getBoundingClientRect().height) + 24 }, '*')).observe($('pageGrid'));
  // the window is as tall as its content, so open the pop-up next to the button that was tapped
  document.addEventListener('click', e => {
    const d = $('markDialog');
    if (!d.open) { d.style.marginTop = Math.max(8, e.clientY - 200) + 'px'; d.style.marginBottom = 'auto'; }
  }, true);

  let started = false;
  window.addEventListener('message', async e => {
    if (started || !DASHBOARD_ORIGINS.includes(e.origin) || e.data?.type !== 'va:launch') return;
    started = true;
    const res = await fetch('/api/launch', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: e.data.token, lecture: e.data.lecture }) });
    const c = await res.json();
    if (!res.ok) { $('saveMsg').textContent = c.error; return; }
    const pick = (id, value) => {
      const sel = $(id);
      if (value && ![...sel.options].some(o => o.value === value)) sel.add(new Option(value, value));
      if (value) sel.value = value;
    };
    pick('facultySel', c.faculty); fillEmailFromFaculty();
    pick('subjectSel', c.subject);
    pick('deptSel', c.dept); refreshYears();
    pick('yearSel', c.year); refreshDivisions();
    pick('divSel', c.division); refreshBatches();
    setKind(c.kind); pick('batchSel', c.batch);
    sendClass();
    if (c.demo) {
      $('saveBtn').disabled = true;
      $('saveMsg').textContent = 'Demo mode: attendance is not saved to Supabase.';
    } else if (!(c.subject && c.dept && c.year && c.division)) {
      $('saveMsg').textContent = 'This lecture does not match a class in the student list. Check the timetable in Supabase.';
    }
  });
  window.parent.postMessage({ type: 'va:ready' }, '*');   // carries no data
}
