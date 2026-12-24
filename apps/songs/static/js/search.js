// The site's search box.
//
// It replaces Pagefind's ready-made search box, which empties its result
// list on every keystroke, so the list flashed while you typed. This box
// uses Pagefind's search API and swaps in the new results only when they
// and their excerpts have loaded, in one step. "Searching for ..." is shown
// only when the list is empty and a search takes longer than
// SEARCHING_DELAY_MS.
//
// The markup (templates/partials/header.html) and the class names are the
// ones Pagefind's search box uses, so pagefind-component-ui.css and the
// .nav-search rules in main.css style it the same way.
//
// A page can have more than one: the collection editor
// (templates/songbooks/collection_edit.html) has its own, in "pick" mode
// (data-pick). There, each result is a row: the song's link, which opens in
// a new tab, and a button from the box's <template class="pick-button">,
// with the song's id (data-song). Enter presses the selected row's button.
// After each search the box fires "results", for js/collection_editor.js
// to set the buttons. With data-all-url, the box lists every song the user
// can see while it's empty (clicked, focused, or cleared): the server's
// list, shaped like Pagefind's results, fetched once. With data-within (a
// collection's page), it finds only the songs whose URLs that lists. A box
// in a hidden wrapper (.nav-search[hidden]) is shown once it's set up, as
// it does nothing without this script. The X at the input's end, shown
// while there's text, empties it.
(() => {
  "use strict";

  const DEBOUNCE_MS = 50;          // wait after the last keystroke before searching
  const SEARCHING_DELAY_MS = 300;  // show "Searching for ..." only for slow searches
  const MAX_RESULTS = 50;

  // ---- Pagefind ------------------------------------------------------------

  // Loaded once for all the page's search boxes, which use the same index.
  let pagefind = null;   // promise of the loaded Pagefind module

  function loadPagefind(root) {
    if (!pagefind) {
      const bundlePath = root.dataset.bundlePath;
      pagefind = import(bundlePath + "pagefind.js").then(async (pf) => {
        const baseUrl = root.dataset.baseUrl || "/";
        await pf.options({ bundlePath, baseUrl });
        // The logged-in user's private songs, from their own index (see
        // apps/songs/search.py). Without it, search still finds public songs.
        const privatePath = root.dataset.privateBundlePath;
        if (privatePath) {
          try {
            await pf.mergeIndex(privatePath, { baseUrl });
          } catch (error) {
            console.warn("Could not load the private search index", error);
          }
        }
        await pf.init();
        return pf;
      });
      pagefind.catch(() => { pagefind = null; }); // try again next time
    }
    return pagefind;
  }

  function setUp(root) {
    const wrapper = root.closest(".nav-search");
    if (wrapper) wrapper.hidden = false;
    const container = root.querySelector(".pf-searchbox");
    const input = root.querySelector(".pf-searchbox-input");
    const clear = root.querySelector(".search-clear");
    const list = root.querySelector(".pf-searchbox-results");
    const status = root.querySelector(".pf-searchbox-status");
    const announcer = root.querySelector("[aria-live]");
    const pickButton = "pick" in root.dataset && root.querySelector("template.pick-button");
    const allUrl = root.dataset.allUrl;
    const within = root.dataset.within && new Set(root.dataset.within.split(" "));
    const found = (items) => (within ? items.filter((item) => within.has(item.url)) : items);
    let allSongs = null;   // promise of the list at allUrl

    let searchId = 0;      // the newest search; older ones are discarded
    let finishedId = 0;    // the newest search whose results are shown
    let selected = -1;     // index of the selected result, or -1

    // ---- Display ------------------------------------------------------------

    function results() {
      return list.querySelectorAll(".pf-searchbox-result");
    }

    function isOpen() {
      return container.classList.contains("open");
    }

    function open() {
      container.classList.add("open");
      input.setAttribute("aria-expanded", "true");
    }

    function close() {
      container.classList.remove("open");
      input.setAttribute("aria-expanded", "false");
      select(-1);
    }

    function select(index, scroll = false) {
      const items = results();
      selected = items.length ? Math.max(-1, Math.min(index, items.length - 1)) : -1;
      items.forEach((item, i) => {
        const on = i === selected;
        item.setAttribute("aria-selected", on ? "true" : "false");
        item.toggleAttribute("data-pf-selected", on);
      });
      if (selected >= 0) {
        input.setAttribute("aria-activedescendant", items[selected].id);
        if (scroll) items[selected].scrollIntoView({ block: "nearest" });
      } else {
        input.removeAttribute("aria-activedescendant");
      }
    }

    function showStatus(text, kind) {
      status.textContent = text;
      status.className = `pf-searchbox-status pf-searchbox-${kind}`;
      status.hidden = false;
    }

    function hideStatus() {
      status.hidden = true;
    }

    function resultElement(data, index) {
      const id = `${list.id}-${index}`;
      const link = document.createElement("a");
      link.href = data.url;
      // In pick mode, the option is a row holding the link and the button.
      const option = pickButton ? document.createElement("div") : link;
      option.className = "pf-searchbox-result";
      option.id = id;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      option.setAttribute("aria-labelledby", `${id}-title`);
      option.setAttribute("aria-describedby", `${id}-excerpt`);

      const title = document.createElement("p");
      title.className = "pf-searchbox-result-title";
      title.id = `${id}-title`;
      title.textContent = (data.meta && data.meta.title) || data.url;

      const excerpt = document.createElement("p");
      excerpt.className = "pf-searchbox-result-excerpt";
      excerpt.id = `${id}-excerpt`;
      // Pagefind's excerpt is escaped text with <mark> around the matches.
      excerpt.innerHTML = data.excerpt;

      link.append(title, excerpt);
      if (pickButton) {
        link.target = "_blank";
        option.classList.add("pf-searchbox-result--pick");
        option.append(link);
        // Songs indexed before ids were (data.meta.song_id) can't be picked
        // until the index is rebuilt.
        if (data.meta && data.meta.song_id) {
          const button = pickButton.content.firstElementChild.cloneNode(true);
          button.dataset.song = data.meta.song_id;
          option.append(button);
        }
      }
      return option;
    }

    // Show the results of a finished search. This is the only place the list
    // changes while there is a query, and it changes in one step.
    function render(id, query, items) {
      finishedId = id;
      list.replaceChildren(...items.map(resultElement));
      root.dispatchEvent(new CustomEvent("results"));
      if (items.length) {
        hideStatus();
        select(0);
        announcer.textContent = query ? `${items.length} result${items.length === 1 ? "" : "s"} for ${query}`
          : "TODO: copy";  // every song (allUrl)
      } else {
        select(-1);
        const none = query ? `No results for ${query}` : "TODO: copy";  // no songs at all (allUrl)
        showStatus(none, "empty");
        announcer.textContent = none;
      }
      open();
    }

    // ---- Searching ----------------------------------------------------------

    async function runSearch(id, query) {
      if (id !== searchId) return;
      try {
        const pf = await loadPagefind(root);
        const search = await pf.search(query);
        if (id !== searchId) return;
        // Only data() says a result's URL, so with data-within, load them a
        // batch at a time until there are enough of its songs.
        let items = [];
        for (let i = 0; i < search.results.length && items.length < MAX_RESULTS; i += MAX_RESULTS) {
          const batch = await Promise.all(search.results.slice(i, i + MAX_RESULTS).map((r) => r.data()));
          if (id !== searchId) return;
          items.push(...found(batch));
          if (!within) break;
        }
        items = items.slice(0, MAX_RESULTS);
        render(id, query, items);
      } catch (error) {
        console.error(error);
        if (id !== searchId) return;
        finishedId = id;
        list.replaceChildren();
        select(-1);
        showStatus("Search failed", "empty");
        open();
      }
    }

    function showAll() {
      const id = ++searchId;
      allSongs ||= fetch(allUrl).then((response) => (response.ok ? response.json() : Promise.reject(response)));
      allSongs.then(
        (items) => { if (id === searchId) render(id, "", found(items)); },
        () => { allSongs = null; },  // try again next time
      );
    }

    function startSearch() {
      const query = input.value.trim();
      if (!query && allUrl) {
        showAll();
        return;
      }
      const id = ++searchId;
      if (!query) {
        list.replaceChildren();
        hideStatus();
        close();
        announcer.textContent = "";
        return;
      }
      // With results on screen, keep them until the new ones are ready.
      // With an empty list, say "Searching for ..." if this search is slow.
      setTimeout(() => {
        if (id === searchId && finishedId !== id && !results().length) {
          showStatus(`Searching for ${query}...`, "loading");
          open();
        }
      }, SEARCHING_DELAY_MS);
      setTimeout(() => runSearch(id, query), DEBOUNCE_MS);
    }

    // ---- Events -------------------------------------------------------------

    input.addEventListener("focus", () => { loadPagefind(root).catch(() => {}); });
    // Every song, before anything is typed (or after Escape closed the list).
    ["focus", "click"].forEach((type) => input.addEventListener(type, () => {
      if (allUrl && !isOpen() && !input.value.trim()) showAll();
    }));
    input.addEventListener("input", startSearch);
    input.addEventListener("input", () => { clear.hidden = !input.value; });
    clear.addEventListener("click", () => {
      input.value = "";
      clear.hidden = true;
      input.focus();
      startSearch();
    });

    input.addEventListener("keydown", (event) => {
      if (event.isComposing) return; // typing with an input method editor
      const hasQuery = input.value.trim() !== "";
      const count = results().length;
      switch (event.key) {
        case "ArrowDown":
          event.preventDefault();
          if (!isOpen() && hasQuery) {
            open();
            select(0, true);
          } else if (isOpen() && count) {
            select(selected + 1, true);
          }
          break;
        case "ArrowUp":
          event.preventDefault();
          if (isOpen() && count) select(Math.max(selected - 1, 0), true);
          break;
        case "Enter":
          if (isOpen() && selected >= 0) {
            event.preventDefault();
            const option = results()[selected];
            if (pickButton) {
              option.querySelector("button")?.click();
            } else {
              close();
              window.location.href = option.href;
            }
          } else if (!isOpen() && hasQuery) {
            event.preventDefault();
            if (count || !status.hidden) {
              open();
              select(0);
            } else {
              startSearch();
            }
          } else if (pickButton) {
            event.preventDefault();  // never submits the form it's in (the collection editor's)
          }
          break;
        case "Escape":
          if (isOpen()) {
            event.preventDefault();
            close();
          }
          break;
        case "Tab":
          close();
          break;
      }
    });

    // Hovering a result selects it, as in Pagefind's search box.
    list.addEventListener("mousemove", (event) => {
      const link = event.target.closest(".pf-searchbox-result");
      if (!link) return;
      const index = Array.prototype.indexOf.call(results(), link);
      if (index !== selected) select(index);
    });

    list.addEventListener("click", (event) => {
      // In pick mode the link opens a new tab, and the list stays.
      if (event.target.closest("a") && !pickButton) close();
    });

    document.addEventListener("click", (event) => {
      if (isOpen() && !root.contains(event.target)) close();
    });
  }

  document.querySelectorAll("pagefind-searchbox[data-bundle-path]").forEach(setUp);
})();
