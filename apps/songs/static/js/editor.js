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

// Grow with the text, so the box never scrolls on its own.
function fit(el) {
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight}px`;
}

box.classList.add("editor__lyrics--live");
paint();
fit(textarea);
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

form.querySelectorAll(".editor__title, .editor__details textarea").forEach((el) => {
  fit(el);
  el.addEventListener("input", () => fit(el));
});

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
window.addEventListener("resize", () => fit(textarea));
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
