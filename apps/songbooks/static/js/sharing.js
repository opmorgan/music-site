// The Sharing page's username box suggests the usernames that contain what's
// typed (apps.songbooks.sharing.user_search), in its <datalist>. Without
// this, the whole username is typed.

const DEBOUNCE_MS = 150;

const box = document.querySelector("input[list][data-search-url]");
const suggestions = document.getElementById(box?.getAttribute("list"));
let timer;
let latest = 0;  // the newest search; older answers are dropped

box?.addEventListener("input", () => {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const id = ++latest;
    const q = box.value.trim();
    let users = [];
    if (q) {
      try {
        const response = await fetch(`${box.dataset.searchUrl}?q=${encodeURIComponent(q)}`);
        users = (await response.json()).users;
      } catch {
        return;  // keep the suggestions there are
      }
    }
    if (id !== latest) return;
    suggestions.replaceChildren(...users.map((name) => Object.assign(document.createElement("option"), { value: name })));
  }, DEBOUNCE_MS);
});
