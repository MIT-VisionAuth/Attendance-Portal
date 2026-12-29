// Camera status in the footer, and the faculty name in the header
function setStatus(kind, text) {
  const colour = { ready: 'bg-green-500', busy: 'bg-amber-400', error: 'bg-red-500' }[kind];
  document.getElementById('statusDot').className = colour;
  document.getElementById('statusText').textContent = 'Camera: ' + text;
}

function showFaculty() {
  const name = document.getElementById('facultySel')?.value || 'Faculty';
  document.getElementById('whoName').textContent = name;
  document.getElementById('whoInitials').textContent = name.split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase();
}
document.addEventListener('change', showFaculty);
window.addEventListener('load', showFaculty);
