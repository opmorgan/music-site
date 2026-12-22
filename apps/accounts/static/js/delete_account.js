// Delete account (templates/accounts/delete_account.html): the Delete
// button stays off (pale) until the phrase is typed in full and a password
// is entered, then turns the usual red. Without this, the server checks
// both.

const button = document.querySelector("button[data-phrase]");
const { phrase, password } = button.form.elements;
const update = () => {
  button.disabled = phrase.value.trim() !== button.dataset.phrase || !password.value;
};
button.form.addEventListener("input", update);
update();
