// The header's menus (+ and the account menu, details.hover-menu) open
// when pointed at, where there's a mouse. They're <details>, so clicking,
// tapping and the keyboard open them too, and they work without this.
// Each reaches down to the navbar's bottom edge, where its list hangs
// (main.css), so the pointer crosses no gap and the menu closes as soon
// as it leaves, unless a click opened it.

// Wrapped, like js/search.js, as it's on every page: its names stay its own.
(() => {
  const menus = document.querySelectorAll("details.hover-menu");
  const navbar = document.querySelector(".navbar");
  const search = document.querySelector(".nav-search");

  // A hanging list reaches from the search box's right edge to the
  // navbar's, so both menus' lists are as wide. (On phones the account
  // menu's list isn't hanging: it opens in place, in the ☰ menu.)
  function stretch(menu) {
    const list = menu.querySelector("ul");
    if (getComputedStyle(list).position !== "absolute") {
      list.style.left = "";
      return;
    }
    list.style.left = `${search.getBoundingClientRect().right - navbar.getBoundingClientRect().left}px`;
  }

  // A menu opened by a click on its name (or a key) stays open when the
  // pointer leaves, until its name is clicked again, something else on the
  // page is clicked, Escape is pressed, or the other menu is pointed at.
  let pinned = null;

  function close(menu) {
    menu.open = false;
    if (pinned === menu) pinned = null;
  }

  menus.forEach((menu) => {
    menu.addEventListener("toggle", () => { if (menu.open) stretch(menu); });
    menu.querySelector("summary").addEventListener("click", (event) => {
      if (menu.open && pinned !== menu) {
        // Opened by pointing: the click keeps it open, rather than closing
        // it under the pointer.
        event.preventDefault();
        pinned = menu;
      } else {
        pinned = menu.open ? null : menu;  // and the click opens or closes it
      }
    });
  });

  document.addEventListener("click", (event) => {
    if (pinned && !pinned.contains(event.target)) close(pinned);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && pinned) {
      const menu = pinned;
      close(menu);
      menu.querySelector("summary").focus();
    }
  });

  if (matchMedia("(hover: hover)").matches) {
    menus.forEach((menu) => {
      menu.addEventListener("mouseenter", () => {
        stretch(menu);
        menus.forEach((other) => { if (other !== menu) close(other); });
        menu.open = true;
      });
      menu.addEventListener("mouseleave", () => { if (pinned !== menu) close(menu); });
    });
  }
})();
