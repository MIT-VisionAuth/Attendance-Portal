const $ = id => document.getElementById(id);
const video = $('video'), overlay = $('overlay'), ctx = overlay.getContext('2d');
const grab = document.createElement('canvas');             // off-screen canvas used to capture one frame
let busy = false, auto = false, timer = null, clearTimer = null;
// Tiny helper: create an element with classes and TEXT (textContent only, so no HTML injection is possible)
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };

