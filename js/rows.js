// ================= rendering =================
// POST JSON, then redraw everything from the server's answer
async function postJSON(url, body) {
  const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const d = await res.json();
  if (!res.ok) throw new Error(d.error || 'Request failed');
  applyState(d);
  return d;
}
const run = p => p.catch(e => alert(e.message));
const act = (label, cls, fn) => {                          // small action button inside a row
  const b = el('button', 'text-xs font-bold rounded-lg px-3 py-1.5 border bg-white/70 ' + cls, label);
  b.type = 'button'; b.addEventListener('click', fn); return b;
};

// How a row looks per state. Same colours as the face boxes and the Excel sheet.
const LOOK = {
  present:      { box: 'bg-green-100 border-green-500 text-green-900',    chip: 'bg-green-600',  label: 'Present' },
  official:     { box: 'bg-purple-100 border-purple-500 text-purple-900', chip: 'bg-purple-600', label: 'Official duty' },
  absent:       { box: 'bg-red-100 border-red-500 text-red-900',          chip: 'bg-red-600',    label: 'Absent' },
  outside:      { box: 'bg-blue-100 border-blue-500 text-blue-900',       chip: 'bg-blue-600',   label: 'Other class' },
  unidentified: { box: 'bg-yellow-100 border-yellow-500 text-yellow-900', chip: 'bg-yellow-600', label: 'Not identified' },
};

// One person (or one unidentified face) as a row: name + details on the left, status chip + buttons on the right.
function personRow(kind, s, flash) {
  const look = LOOK[kind];
  let label = look.label;
  if (s.status === 'Present (confirmed by faculty)') label = 'Confirmed';
  if (s.status === 'Present (added from another class)') label = 'Added';
  if (s.state === 'skipped') label = 'Not added';
  const li = el('li', 'rounded-xl border-l-4 px-3 py-2 ' + look.box + (s.state === 'skipped' ? ' opacity-60' : '') + (flash ? ' flash' : ''));
  const top = el('div', 'flex items-start justify-between gap-2'), who = el('div', 'min-w-0');
  who.append(el('p', 'text-sm font-bold break-words', s.name));
  const meta = [s.prn && 'PRN ' + s.prn, s.division && s.division !== '-' && 'Div ' + s.division,
                s.batch && s.batch !== '-' && 'Batch ' + s.batch].filter(Boolean).join(' · ');
  if (meta) who.append(el('p', 'text-xs opacity-80', meta));
  top.append(who, el('span', 'shrink-0 rounded-full px-2 py-0.5 text-[11px] font-bold text-white ' + look.chip, label));
  li.append(top);
  if (s.remark) li.append(el('p', 'mt-1 text-xs', s.remark));

  const bar = el('div', 'mt-2 flex flex-wrap gap-2');
  if (kind === 'absent') bar.append(act('Official duty', 'border-red-600', () => openDialog('od', s)));
  if (kind === 'unidentified') bar.append(act('Confirm student', 'border-yellow-600', () => openDialog('face', s)));
  if (kind === 'outside' && s.state === 'pending') bar.append(
    act('Add to attendance', 'border-blue-600', () => run(postJSON(URLS.outside, { prn: s.prn, action: 'add', by: $('facultySel').value }))),
    act("Don't add", 'border-slate-400', () => run(postJSON(URLS.outside, { prn: s.prn, action: 'skip' }))));
  if (s.undo || s.state === 'skipped') bar.append(act('Undo', 'border-slate-400', () => run(postJSON(URLS.undo, { prn: s.prn }))));
  if (bar.children.length) li.append(bar);
  return li;
}

let lastLists = {}, prevGroup = {};                        // lastLists: the dialog needs the absent list; prevGroup: spots new "present" rows
function renderClass(lists, hasData, classOk, classSize) {
  lastLists = lists;
  const roster = lists.roster || [], other = lists.other || [], yellow = lists.unidentified || [];
  const count = g => roster.filter(s => s.group === g).length;

  // header: how many are present / on duty / absent
  $('rosterChips').replaceChildren(...['present', 'official', 'absent'].filter(g => roster.length && (g !== 'official' || count(g)))
    .map(g => el('span', 'rounded-full px-2.5 py-1 text-xs font-bold text-white ' + LOOK[g].chip, count(g) + ' ' + LOOK[g].label.toLowerCase())));
  $('rosterSub').textContent = !classOk ? 'Select the class in Class details (Dept, Year, Division, and Batch for a lab) to see the student list.'
    : !roster.length ? 'No student in the student list matches this class.'
    : roster.length + ' students in the selected class' + (hasData ? '' : ' · scan a class photo to mark them present');

  // the single class list: sorted by the server, so rows never jump when a status changes
  $('rosterList').replaceChildren(...roster.map(s => personRow(s.group, s, prevGroup[s.prn] && prevGroup[s.prn] !== 'present' && s.group === 'present')));
  prevGroup = Object.fromEntries(roster.map(s => [s.prn, s.group]));

  // other division / batch (blue) + the question to the user
  const waiting = other.filter(s => s.state === 'pending').length;
  $('otherBlock').classList.toggle('hidden', !other.length);
  $('otherCount').textContent = waiting || other.length;
  $('otherHint').classList.toggle('hidden', !waiting);
  $('otherHint').textContent = waiting + ' recognised student' + (waiting === 1 ? ' belongs' : 's belong')
    + ' to another division / batch. Add them to this attendance?';
  $('otherList').replaceChildren(...other.map(s => personRow(s.group === 'outside' ? 'outside' : s.group, s)));

  // unidentified faces (yellow)
  $('yellowBlock').classList.toggle('hidden', !yellow.length);
  $('yellowCount').textContent = yellow.length;
  $('yellowList').replaceChildren(...yellow.map(s => personRow('unidentified', s)));
}

