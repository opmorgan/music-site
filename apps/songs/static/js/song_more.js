// The song page's collection checkboxes save as soon as they change, in the
// background, so the Save button is only needed without this script.
document.querySelectorAll(".song-collections").forEach((form) => {
  form.querySelector("button").hidden = true;
  form.addEventListener("change", () => {
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "fetch" },
    }).then((response) => {
      if (!response.ok) form.submit();  // let the server say what went wrong
    });
  });
});
