// ================= start =================
renderClass({}, false, false, 0);
sendClass().catch(() => {});      // also reloads the lists + saved photos, so a page refresh loses nothing
startCamera();
