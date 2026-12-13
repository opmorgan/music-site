// The song editor's lyrics box, coloured the way the song page shows the
// lyrics: behind the (transparent) text box, a copy of its text, one line
// per element, styled by section. The text box still does all the editing,
// so typing, undo and paste work as usual.
//
// The section rules match apps/songs/song_format.py: a blank line ends a
// stanza, and a stanza with no header starts as a verse.

const HEADER_RE = /^\[([^\[\]]*)\]$/;
const SET_OFF_TYPES = new Set(["chorus", "prechorus", "postchorus", "refrain"]);

const form = document.querySelector(".editor");
const box = form.querySelector(".editor__lyrics");
const textarea = box.querySelector("textarea");
const backdrop = box.querySelector(".editor__backdrop");
// Lines the server found problems on, marked until the first edit.
let errorLines = new Set(box.dataset.errorLines.split(",").filter(Boolean).map(Number));

function paint() {
  backdrop.replaceChildren();
  let type = null;
  textarea.value.split("\n").forEach((raw, i) => {
    const line = document.createElement("div");
    const header = raw.trim().match(HEADER_RE);
    line.textContent = raw || " ";
    if (!raw.trim()) {
      type = null;
    } else if (header) {
      type = header[1];
      line.className = "editor__header";
    } else if (SET_OFF_TYPES.has(type)) {
      line.className = "editor__set-off";
    }
    if (errorLines.has(i + 1)) line.classList.add("editor__error");
    backdrop.append(line);
  });
}

// Grow with the text, a whole line at a time, so the box never scrolls on
// its own. The height is in lines (lh), and a line is as tall in any font
// (line-height is a multiple of the font size), so it changes only when
// the text wraps onto more or fewer lines, not when the font loads.
// The boxes are content-box (main.css), so padding and border are extra.
// A new song's lyrics box is never shorter than its placeholder (the
// example), at the box's width.
const isNew = box.classList.contains("editor__lyrics--new");
function fit(el) {
  const lines = Math.max(linesOf(el), el === textarea && isNew ? placeholderLines(el) : 1);
  el.style.height = `${lines}lh`;
}

function linesOf(el) {
  // The other boxes are at least their rows tall ("auto"); the lyrics are as
  // tall as they are (see fit()).
  el.style.height = el === textarea ? "0" : "auto";
  const style = getComputedStyle(el);
  const lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.5;
  const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
  return Math.max(1, Math.round((el.scrollHeight - padding) / lineHeight));
}

// How many lines el's placeholder takes, measured in a hidden copy of el
// holding it as text. Kept until the width changes (or the font loads).
let placeholderSize = {};
function placeholderLines(el) {
  const width = getComputedStyle(el).width;
  if (placeholderSize.width !== width) {
    const copy = el.cloneNode(false);
    copy.removeAttribute("name");
    copy.value = el.placeholder;
    copy.style.cssText = `position: absolute; visibility: hidden; width: ${width};`;
    el.after(copy);
    placeholderSize = { width, lines: linesOf(copy) };
    copy.remove();
  }
  return placeholderSize.lines;
}

box.classList.add("editor__lyrics--live");
paint();
// The title is one line: Enter doesn't add another, and pasted line breaks
// become spaces.
const title = form.querySelector(".editor__title");
if (title) {
  title.addEventListener("keydown", (event) => {
    if (event.key === "Enter") event.preventDefault();
  });
  title.addEventListener("input", () => {
    if (title.value.includes("\n")) title.value = title.value.replace(/\s*\n\s*/g, " ");
  });
}

const fitted = [textarea, ...form.querySelectorAll(".editor__title, .editor__details textarea")];
fitted.forEach((el) => {
  fit(el);
  if (el !== textarea) el.addEventListener("input", () => fit(el));
});
// In case the site's font wraps a long line differently from the fallback
// font shown first. Otherwise nothing changes.
document.fonts.ready.then(() => {
  placeholderSize = {};
  fitted.forEach(fit);
});

// The section break stays still going from the song page to here and back
// (js/keep_line.js): Save and Cancel both go back to the song, which is
// Cancel's link (for a song that exists).
const line = form.querySelector(".section-break");
keepLine(line);
const back = form.querySelector(".editor__actions a[data-keep-line]");
if (back) {
  back.addEventListener("click", () => noteLine(line, back.href));
  form.addEventListener("submit", () => noteLine(line, back.href));
}

// Only public songs are featured: the featured checkbox shows only while
// Public is chosen, and is unchecked when it's hidden.
const featured = form.querySelector(".editor__featured");
if (featured) {
  form.querySelectorAll('input[name="visibility"]').forEach((radio) => {
    radio.addEventListener("change", () => {
      featured.hidden = radio.value !== "public";
      if (featured.hidden) featured.querySelector("input").checked = false;
    });
  });
}

let dirty = false;
textarea.addEventListener("input", () => {
  errorLines = new Set();
  paint();
  fit(textarea);
});
window.addEventListener("resize", () => fitted.forEach(fit));
form.addEventListener("input", () => { dirty = true; });
form.addEventListener("submit", () => { dirty = false; });
window.addEventListener("beforeunload", (event) => {
  if (dirty) event.preventDefault();
});

// Cmd-S or Ctrl-S saves.
document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key === "s") {
    event.preventDefault();
    form.requestSubmit();
  }
});
