// The song page's collection checkboxes save as soon as they change, in the
// background, so the Save button is only needed without this script.
// Ticking a shared collection for the user's own private song shares the
// song, so the server asks first (409) and this asks them.
document.querySelectorAll(".song-collections").forEach((form) => {
  form.querySelector("button").hidden = true;
  const save = (confirmed) => {
    const body = new FormData(form);
    if (confirmed) body.set("confirm", "1");
    return fetch(form.action, { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
  };
  form.addEventListener("change", async (event) => {
    try {
      let response = await save(false);
      if (response.status === 409) {
        if (!confirm(form.dataset.confirmSharing)) {
          event.target.checked = false;
          return;
        }
        response = await save(true);
      }
      // 204 is saved. Anything else, such as the sign-in page (if they've
      // signed out in another tab), isn't: let the server say what went wrong.
      if (response.status !== 204) form.submit();
    } catch {
      // No connection, so nothing was saved: undo the tick.
      event.target.checked = !event.target.checked;
    }
  });
});

// The section break stays still going to the editor and back
// (js/keep_line.js). Back from the editor, the details are open, as they
// were when the editor was opened.
const more = document.querySelector(".song-more");
const line = more?.querySelector(".section-break");
document.querySelectorAll("a[data-keep-line]").forEach((link) => {
  link.addEventListener("click", () => noteLine(line, link.href));
});
keepLine(line, () => { more.open = true; });
