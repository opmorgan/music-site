// The sign-in and password forms (templates/account/card_fields.html).
//
// Shows the show/hide buttons, and checks the rules listed under the
// password fields as you type: each is marked met or not, the bars above
// the rules fill in, and the submit button waits until every rule is met.
// Without this script the form still works: the server checks everything
// when it's sent.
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

  const rules = [...form.querySelectorAll("li[data-check]")];
  if (!rules.length) return;
  const submit = form.querySelector(".button-primary");
  const meters = [...form.querySelectorAll(".password-meter")];
  for (const meter of meters) meter.hidden = false;

  const value = (name) => form.elements[name].value;
  const checks = {
    length: (rule) => value("password1").length >= Number(rule.dataset.minLength),
    numeric: () => value("password1") !== "" && !/^\d+$/.test(value("password1")),
    match: () => value("password1") !== "" && value("password1") === value("password2"),
  };

  function update() {
    for (const rule of rules) rule.classList.toggle("met", checks[rule.dataset.check](rule));
    for (const meter of meters) {
      const met = meter.parentElement.querySelectorAll("li.met").length;
      [...meter.children].forEach((bar, i) => bar.classList.toggle("on", i < met));
    }
    submit.disabled = !rules.every((rule) => rule.classList.contains("met"));
  }

  form.addEventListener("input", update);
  update();
})();
