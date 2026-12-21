// Manage collections (templates/songbooks/collection_manage.html): the
// arrows move a row up or down, in place of typing order numbers. The
// numbers, hidden, follow the rows, and Save sends them.

const rows = document.querySelector(".manage-collections");

function renumber() {
  rows.querySelectorAll(".manage-collections__order").forEach((field, i) => { field.value = i + 1; });
}

rows.querySelectorAll(".manage-collections__order").forEach((field) => { field.hidden = true; });
rows.querySelectorAll(".manage-collections__move").forEach((button) => { button.hidden = false; });

rows.addEventListener("click", (event) => {
  const button = event.target.closest(".manage-collections__move");
  if (!button) return;
  const row = button.closest("li");
  if (button.dataset.move === "-1") {
    row.previousElementSibling?.before(row);
  } else {
    row.nextElementSibling?.after(row);
  }
  renumber();
  button.focus();
});
