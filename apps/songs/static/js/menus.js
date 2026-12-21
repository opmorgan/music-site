// The header's menus (+ and the account menu, details.hover-menu) open
// when pointed at, where there's a mouse. They're <details>, so clicking,
// tapping and the keyboard open them too, and they work without this.

const LEAVE_MS = 300;  // time to cross the gap between a menu's name and its list

if (matchMedia("(hover: hover)").matches) {
  document.querySelectorAll("details.hover-menu").forEach((menu) => {
    let timer;
    menu.addEventListener("mouseenter", () => {
      clearTimeout(timer);
      menu.open = true;
    });
    menu.addEventListener("mouseleave", () => {
      timer = setTimeout(() => { menu.open = false; }, LEAVE_MS);
    });
    // A click on the name of a menu that pointing opened would close it
    // under the pointer. (A key press is a click with no detail: it still
    // opens and closes the menu.)
    menu.querySelector("summary").addEventListener("click", (event) => {
      if (event.detail && menu.open) event.preventDefault();
    });
  });
}
