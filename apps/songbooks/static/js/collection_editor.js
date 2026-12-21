// The collection editor's songs (templates/songbooks/collection_edit.html).
// The search box's + adds a song and − takes one out, each saved at once in
// the background through the songs form, so the editor's own fields are
// left as they are. A song already in the collection shows ✓ in the search
// results instead of +.

const songsForm = document.getElementById("collection-songs");
const songs = document.querySelector(".collection-songs");
const rowTemplate = document.querySelector("template.collection-song");
const searchBox = document.querySelector(".collection-search");
const search = searchBox.querySelector("pagefind-searchbox");

// The search box needs this script (and js/search.js), so it's hidden without it.
searchBox.hidden = false;

// Send add=<id> or remove=<id>, and say whether it was saved. Adding the
// user's own private song to a shared collection shares it, so the server
// asks first (409), and this asks them. Anything else but 204, such as the
// sign-in page (signed out in another tab) or a song featured can't take,
// posts the form instead, so the server says what went wrong.
async function send(name, id, confirmed = false) {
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

// + for a song not in the collection, ✓ for one that is.
function markResults() {
  const ids = inCollection();
  search.querySelectorAll("button[data-song]").forEach((button) => {
    const added = ids.has(button.dataset.song);
    button.textContent = added ? "✓" : "+";
    button.disabled = added;
    button.setAttribute("aria-label", added ? button.dataset.labelAdded : button.dataset.labelAdd);
  });
}

search.addEventListener("results", markResults);

search.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-song]");
  if (!button || button.disabled) return;
  const id = button.dataset.song;
  button.disabled = true;
  let saved = false;
  try {
    saved = await send("add", id);
  } catch {}  // no connection: nothing was saved
  if (!saved) {
    button.disabled = false;
    return;
  }
  const link = button.closest(".pf-searchbox-result").querySelector("a");
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  row.dataset.song = id;
  row.querySelector("a").href = link.href;
  row.querySelector("a").textContent = link.querySelector(".pf-searchbox-result-title").textContent;
  row.querySelector("button").value = id;
  songs.append(row);
  markResults();
});

songs.addEventListener("click", async (event) => {
  const button = event.target.closest("button[name=remove]");
  if (!button) return;
  event.preventDefault();
  try {
    if (!(await send("remove", button.value))) return;
  } catch {
    return;  // no connection: nothing was saved
  }
  button.closest("li").remove();
  markResults();
});
