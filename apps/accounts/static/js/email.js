// The Manage Email page (templates/account/email.html): turns off Make
// Primary and Remove while they can't be used on the selected address
// (allauth's rules: can_mark_as_primary and can_delete_email). Without this
// script they can always be pressed, and allauth refuses.
(() => {
  "use strict";

  const makePrimary = document.querySelector('button[name="action_primary"]');
  if (!makePrimary) return; // only one address
  const form = makePrimary.form;
  const remove = form.querySelector('button[name="action_remove"]');
  const anyVerified = form.querySelector('input[name="email"]:not([data-unverified])') !== null;

  function update() {
    const selected = form.querySelector('input[name="email"]:checked');
    const isPrimary = !selected || selected.hasAttribute("data-primary");
    const isUnverified = !selected || selected.hasAttribute("data-unverified");
    remove.disabled = isPrimary;
    makePrimary.disabled = isPrimary || (isUnverified && anyVerified);
  }

  form.addEventListener("change", update);
  update();
})();
