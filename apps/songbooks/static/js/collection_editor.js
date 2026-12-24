// The collection editor's songs (templates/songbooks/collection_edit.html).
// The search box's + adds a song, − takes one out, and ↑ and ↓ move one.
// In a saved collection, adding and taking out are saved at once in the
// background through the songs form, so the editor's own fields are left
// as they are. Each row's songs field posts the order with the editor, on
// Save (and a new collection's songs, which has no songs form yet). A song
// already in the collection shows ✓ in the search results instead of +,
// which takes it out.

const songsForm = document.getElementById("collection-songs");
const songs = document.querySelector(".collection-songs");
const rowTemplate = document.querySelector("template.collection-song");
const searchBox = document.querySelector(".collection-search");
const search = searchBox.querySelector("pagefind-searchbox");

// The arrows need this script, so they're hidden without it. (js/search.js
// shows the search box.)
function showArrows(row) {
  row.querySelectorAll(".edit-list__move").forEach((button) => { button.hidden = false; });
}
showArrows(songs);

// Send add=<id> or remove=<id>, and say whether it was saved. Adding the
// user's own private song to a shared collection shares it, so the server
// asks first (409), and this asks them. Anything else but 204, such as the
// sign-in page (signed out in another tab) or a song featured can't take,
// posts the form instead, so the server says what went wrong.
async function send(name, id, confirmed = false) {
  if (!songsForm) return true;  // a new collection: the row is all there is
  const body = new FormData(songsForm);
  body.set(name, id);
  if (confirmed) body.set("confirm", "1");
  const response = await fetch(songsForm.action, {
    method: "POST",
    body,
    headers: { "X-Requested-With": "fetch" },
  });
  if (response.status === 204) return true;
  if (response.status === 409 && !confirmed) {
    return confirm(songsForm.dataset.confirmSharing) && send(name, id, true);
  }
  const field = Object.assign(document.createElement("input"), { type: "hidden", name, value: id });
  songsForm.append(field);
  songsForm.submit();
  return false;
}

function inCollection() {
  return new Set([...songs.querySelectorAll("li[data-song]")].map((row) => row.dataset.song));
}

// + for a song not in the collection, ✓ for one that is (aria-pressed:
// main.css). Clicking + adds the song, and ✓ takes it out.
function markResults() {
  const ids = inCollection();
  search.querySelectorAll("button[data-song]").forEach((button) => {
    const added = ids.has(button.dataset.song);
    button.setAttribute("aria-pressed", added);
    button.setAttribute("aria-label", added ? button.dataset.labelRemove : button.dataset.labelAdd);
  });
}

search.addEventListener("results", markResults);

// A row in the songs for a song picked in the search box (its button).
function addRow(id, button) {
  const link = button.closest(".pf-searchbox-result").querySelector("a");
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  row.dataset.song = id;
  row.querySelector("a").href = link.href;
  row.querySelector("a").textContent = link.querySelector(".pf-searchbox-result-title").textContent;
  row.querySelector("button[name=remove]").value = id;
  row.querySelector("input[name=songs]").value = id;
  showArrows(row);
  songs.append(row);
  markResults();
}

// Take a song out, from its row's − or its ✓ in the search results.
async function remove(id) {
  if (!(await send("remove", id))) return;
  songs.querySelector(`li[data-song="${id}"]`).remove();
  markResults();
}

search.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-song]");
  if (!button || button.disabled) return;  // disabled while it saves
  const id = button.dataset.song;
  button.disabled = true;
  try {
    if (button.getAttribute("aria-pressed") === "true") {
      await remove(id);
    } else if (await send("add", id)) {
      addRow(id, button);
    }
  } catch {}  // no connection: nothing was saved
  button.disabled = false;
});

songs.addEventListener("click", async (event) => {
  const move = event.target.closest(".edit-list__move");
  if (move) {
    const row = move.closest("li");
    if (move.dataset.move === "-1") {
      row.previousElementSibling?.before(row);
    } else {
      row.nextElementSibling?.after(row);
    }
    move.focus();
    return;
  }
  const button = event.target.closest("button[name=remove]");
  if (!button) return;
  event.preventDefault();
  try {
    await remove(button.value);
  } catch {}  // no connection: nothing was saved
});
