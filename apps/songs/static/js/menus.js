// The header's menus (+ and the account menu, details.hover-menu) open
// when pointed at, where there's a mouse. They're <details>, so clicking,
// tapping and the keyboard open them too, and they work without this.
// Each reaches down to the navbar's bottom edge, where its list hangs
// (main.css), so the pointer crosses no gap and the menu closes as soon
// as it leaves, unless a tap or a key opened it.
//
// With a mouse, clicking a menu's name goes to its data-href (Collections,
// the username), and clicking the +, which has none, does nothing: pointing
// already opened it. On phones, from the keyboard, and in the ☰ menu
// (whose lists don't hang: see hangs()), the first tap, key or click opens
// the menu and the second goes to its data-href, or closes it.

// Wrapped, like js/search.js, as it's on every page: its names stay its own.
(() => {
  const menus = document.querySelectorAll("details.hover-menu");
  const navbar = document.querySelector(".navbar");
  const search = document.querySelector(".nav-search");
  const hamburger = document.getElementById("menu-toggle");
  const canHover = matchMedia("(hover: hover)").matches;
  const nav = navbar.querySelector("nav");

  // Whether menu's list hangs over the page (main.css). In the ☰ menu (on
  // narrow screens) the lists don't: they open in place, pushing what's
  // below them down. Opening those on hover would move the next one out
  // from under the pointer, so they open on a click, like a tap.
  function hangs(menu) {
    return getComputedStyle(menu.querySelector("ul")).position === "absolute";
  }

  // A hanging list reaches from the search box's right edge to the
  // navbar's, so the menus' lists are as wide, unless that's less than its
  // min-width (main.css). It's lined up on the right, so it grows leftwards.
  // Call it while the menu is open, so the list has a place. (On phones the
  // ☰ menu's lists aren't hanging: they open in place.)
  function stretch(menu) {
    const list = menu.querySelector("ul");
    list.style.width = "";
    if (!hangs(menu)) return;
    list.style.width = `${list.getBoundingClientRect().right - search.getBoundingClientRect().right}px`;
  }

  // A menu opened by a tap on its name (or a key) stays open when the
  // pointer leaves, until its name is tapped again, something else on the
  // page is clicked, Escape is pressed, or the other menu is pointed at.
  let pinned = null;

  function close(menu) {
    menu.open = false;
    if (pinned === menu) pinned = null;
  }

  menus.forEach((menu) => {
    menu.addEventListener("toggle", () => {
      if (!menu.open) return;
      stretch(menu);
      // On phones, the + closes the ☰ menu as it opens (from a click or a
      // tap: while the ☰ menu is open, pointing at the + doesn't open it).
      if (!nav.contains(menu)) hamburger.checked = false;
    });
    const summary = menu.querySelector("summary");
    summary.addEventListener("click", (event) => {
      const { href } = summary.dataset;
      // detail is 0 for a click from the keyboard. While the ☰ menu is
      // open, a click on the + opens it, as a tap does.
      if (canHover && event.detail > 0 && hangs(menu) && !hamburger.checked) {
        event.preventDefault();
        if (href) location.href = href;
      } else if (menu.open && pinned === menu && href) {
        event.preventDefault();
        location.href = href;
      } else {
        pinned = menu.open ? null : menu;  // and the tap opens or closes it
      }
    });
  });

  document.addEventListener("click", (event) => {
    if (pinned && !pinned.contains(event.target)) close(pinned);
    // The ☰ menu opens on a click, and closes on its X or a click outside
    // it. (A click on its button reaches its checkbox too: those toggle it.)
    if (hamburger.checked && !nav.contains(event.target)
        && !event.target.closest("#menu-toggle, .menu-button-container")) {
      hamburger.checked = false;
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && pinned) {
      const menu = pinned;
      close(menu);
      menu.querySelector("summary").focus();
    }
  });

  if (canHover) {
    menus.forEach((menu) => {
      menu.addEventListener("mouseenter", () => {
        // Not in the ☰ menu (see hangs()), nor the + while that's open.
        if (!hangs(menu) || hamburger.checked) return;
        menus.forEach((other) => { if (other !== menu) close(other); });
        menu.open = true;
        stretch(menu);
      });
      menu.addEventListener("mouseleave", () => { if (pinned !== menu && hangs(menu)) close(menu); });
    });
  }
})();
