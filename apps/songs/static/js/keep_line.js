// Keeps the section break (the § line) still on screen when going between
// a song and its editor, so only what's around it changes. Before leaving,
// the page notes how far its line is from the top of the window
// (noteLine); the next page, if it's the one expected, scrolls its own
// line to the same place (keepLine).

const KEEP_LINE = "keep-line";

function noteLine(line, url) {
  sessionStorage.setItem(KEEP_LINE, JSON.stringify({
    path: new URL(url, location.href).pathname,
    top: line.getBoundingClientRect().top,
    at: Date.now(),
  }));
}

// If this page was expected, call prepare (to lay the page out as it
// should be) and put line where it was.
function keepLine(line, prepare = () => {}) {
  let kept = null;
  try {
    kept = JSON.parse(sessionStorage.getItem(KEEP_LINE));
  } catch {}
  sessionStorage.removeItem(KEEP_LINE);
  // A note left by a page that was then not left (say, Cancel, then
  // staying to keep the changes) shouldn't move a later visit.
  if (!line || kept?.path !== location.pathname || Date.now() - kept.at > 10000) return;
  prepare();
  const place = () => window.scrollBy(0, line.getBoundingClientRect().top - kept.top);
  place();
  // Again once the fonts are in, unless the user has scrolled by then.
  let moved = false;
  const stop = () => { moved = true; };
  addEventListener("wheel", stop, { once: true, passive: true });
  addEventListener("touchstart", stop, { once: true, passive: true });
  addEventListener("keydown", stop, { once: true });
  document.fonts.ready.then(() => { if (!moved) place(); });
}
