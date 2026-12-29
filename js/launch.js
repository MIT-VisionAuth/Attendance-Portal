// Inside the faculty dashboard (?embed=1): the lecture arrives from the dashboard, so no class form is needed
if (EMBED) {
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
    // the form stays hidden unless something is missing (for example an unscheduled session)
    $('detailsSection').classList.toggle('need-input', !(c.subject && c.dept && c.year && c.division));
    sendClass();
  });
  window.parent.postMessage({ type: 'va:ready' }, '*');   // carries no data
}
