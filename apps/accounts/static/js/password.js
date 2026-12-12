// The sign-in and password forms (templates/account/card_fields.html).
//
// Shows the show/hide buttons, and checks the new password against the
// rules listed under it as you type: each is marked met or not, the bars
// above the rules fill in, and the submit button waits until the rules
// are met and the two new passwords match. Without this script the form
// still works: the server checks every rule when it's sent.
(() => {
  "use strict";

  const form = document.querySelector(".password-card");
  if (!form) return;

  form.querySelectorAll(".password-input__reveal").forEach((button) => {
    const input = button.parentElement.querySelector("input");
    button.hidden = false;
    button.addEventListener("click", () => {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.setAttribute("aria-pressed", String(show));
    });
  });

  const password1 = form.querySelector('input[name="password1"]');
  const password2 = form.querySelector('input[name="password2"]');
  const submit = form.querySelector(".button-primary");
  const box = form.querySelector(".password-rules");
  if (!password1 || !box) return;
  const rules = [...box.querySelectorAll("li[data-check]")];
  const bars = [...box.querySelectorAll(".password-meter span")];
  box.querySelector(".password-meter").hidden = false;

  const checks = {
    length: (password, rule) => password.length >= Number(rule.dataset.minLength),
    numeric: (password) => password !== "" && !/^\d+$/.test(password),
  };

  function update() {
    const password = password1.value;
    let met = 0;
    for (const rule of rules) {
      const ok = checks[rule.dataset.check](password, rule);
      rule.classList.toggle("met", ok);
      if (ok) met += 1;
    }
    bars.forEach((bar, i) => bar.classList.toggle("on", i < met));
    submit.disabled = met < rules.length || (password2 !== null && password2.value !== password);
  }

  password1.addEventListener("input", update);
  if (password2) password2.addEventListener("input", update);
  update();
})();
