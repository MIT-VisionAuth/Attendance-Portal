// ================= camera =================
let stream = null, facing = 'environment', mirrored = false;   // rear camera first on phones/tablets

function applyMirror() { video.style.transform = mirrored ? 'scaleX(-1)' : 'none'; }
function fitStage() { if (video.videoWidth) $('stage').style.aspectRatio = video.videoWidth + ' / ' + video.videoHeight; }   // stage = real camera shape, so video and overlay line up
video.addEventListener('loadedmetadata', fitStage);

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    $('camMsg').classList.remove('hidden');
    $('camMsg').textContent = 'Camera needs HTTPS (or localhost).'; setStatus('error', 'Unavailable'); return;
  }
  if (stream) stream.getTracks().forEach(t => t.stop());
  stream = null;
  const size = { width: { ideal: 1280 }, height: { ideal: 720 } };
  const attempts = [                                                       // most specific first, plain webcam last
    { video: { facingMode: { exact: facing }, ...size }, audio: false },
    { video: { facingMode: { ideal: facing }, ...size }, audio: false },
    { video: true, audio: false }
  ];
  let lastErr = null;
  for (const c of attempts) {
    try { stream = await navigator.mediaDevices.getUserMedia(c); break; } catch (e) { lastErr = e; }
  }
  if (!stream) {
    $('camMsg').classList.remove('hidden');
    $('camMsg').textContent = 'Could not open the camera: ' + (lastErr ? lastErr.message : 'unknown error'); setStatus('error', 'Not available'); return;
  }
  video.srcObject = stream;
  await video.play();
  $('camMsg').classList.add('hidden');
  const fm = stream.getVideoTracks()[0].getSettings().facingMode;
  if (fm) facing = fm;
  mirrored = !fm || fm === 'user';          // mirror only selfie/laptop cameras, never the rear camera
  applyMirror(); fitStage();
  $('scanBtn').disabled = false; $('autoBtn').disabled = false;
  setStatus('ready', 'Ready');
  try {
    const cams = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'videoinput');
    $('rotateBtn').style.display = cams.length > 1 ? '' : 'none';
  } catch (e) { $('rotateBtn').style.display = ''; }
}

async function rotateCamera() {
  if (busy) return;
  facing = facing === 'environment' ? 'user' : 'environment';
  $('scanBtn').disabled = true; $('autoBtn').disabled = true;
  ctx.clearRect(0, 0, overlay.width, overlay.height);
  await startCamera();
}

