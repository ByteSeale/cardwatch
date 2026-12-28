// Our own confirm pop-up. Any form with a data-confirm="..." message uses it.
// An optional data-confirm-button="..." changes the red button's label.
// Forms with data-keep-scroll bring you back to the same spot on the page afterwards.
const dialog = document.getElementById("confirm-dialog");
const dialogMessage = document.getElementById("confirm-message");
const confirmButton = document.getElementById("confirm-button");
let pendingForm = null;

document.addEventListener("submit", (event) => {
  const form = event.target;
  const message = form.dataset.confirm;

  if (dialog && message && form.dataset.confirmed !== "yes") {
    event.preventDefault();
    pendingForm = form;
    dialogMessage.textContent = message;
    confirmButton.textContent = form.dataset.confirmButton || "Remove";
    dialog.returnValue = "";
    dialog.showModal();
    return;
  }

  if ("keepScroll" in form.dataset) {
    try {
      sessionStorage.setItem("keepScrollY", String(window.scrollY));
    } catch {
      // Storage can be turned off in some browsers. The page just starts at the top.
    }
  }
});

if (dialog) {
  dialog.addEventListener("close", () => {
    if (dialog.returnValue === "confirm" && pendingForm) {
      pendingForm.dataset.confirmed = "yes";
      pendingForm.requestSubmit();
    }
    pendingForm = null;
  });
}


// Go back to the spot you were at before a data-keep-scroll form reloaded the page.
try {
  const savedScroll = sessionStorage.getItem("keepScrollY");
  if (savedScroll !== null) {
    sessionStorage.removeItem("keepScrollY");
    window.scrollTo(0, Number(savedScroll));
  }
} catch {
  // Storage is turned off. Nothing to restore.
}


// Copy buttons: data-copy="some-id" copies the text from the element with that id.
document.querySelectorAll("[data-copy]").forEach((button) => {
  button.addEventListener("click", async () => {
    const field = document.getElementById(button.dataset.copy);
    const original = button.textContent;
    try {
      await navigator.clipboard.writeText(field.value);
      button.textContent = "Copied ✓";
    } catch {
      field.select();
      button.textContent = "Press Ctrl+C";
    }
    setTimeout(() => { button.textContent = original; }, 2000);
  });
});


// Bulk remove on the watchlist
const bulkBar = document.getElementById("bulk-bar");

if (bulkBar) {
  const checkboxes = document.querySelectorAll(".select-card");
  const bulkCount = document.getElementById("bulk-count");
  const bulkForm = document.getElementById("bulk-form");

  function updateBulkBar() {
    const selected = document.querySelectorAll(".select-card:checked").length;
    bulkCount.textContent = selected;
    bulkBar.hidden = selected === 0;
    bulkForm.dataset.confirm = `Stop tracking ${selected} ${selected === 1 ? "card" : "cards"}?`;
  }

  checkboxes.forEach((box) => box.addEventListener("change", updateBulkBar));

  document.getElementById("bulk-select-all").addEventListener("click", () => {
    checkboxes.forEach((box) => { box.checked = true; });
    updateBulkBar();
  });

  document.getElementById("bulk-clear").addEventListener("click", () => {
    checkboxes.forEach((box) => { box.checked = false; });
    updateBulkBar();
  });
}


// Show every <time datetime="..."> in the visitor's own time zone.
const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
document.querySelectorAll("time[datetime]").forEach((el) => {
  el.textContent = timeFormat.format(new Date(el.dateTime));
});



// User menu: close it when you click somewhere else or press Esc.
const userMenu = document.querySelector(".user-menu");

if (userMenu) {
  document.addEventListener("click", (event) => {
    if (!userMenu.contains(event.target)) {
      userMenu.open = false;
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && userMenu.open) {
      userMenu.open = false;
      userMenu.querySelector("summary").focus();
    }
  });
}



// Dark / light mode toggle. The choice is saved in a cookie so the server
// can send the right theme next time, with no flash of the wrong colors.
const themeToggle = document.getElementById("theme-toggle");

if (themeToggle) {
  themeToggle.addEventListener("click", () => {
    const root = document.documentElement;
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;

    const secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `theme=${next}; Max-Age=31536000; Path=/; SameSite=Lax${secure}`;

    themeToggle.setAttribute("aria-label", next === "dark" ? "Switch to light mode" : "Switch to dark mode");
    themeToggle.querySelector("span").textContent = next === "dark" ? "☀" : "☾";
  });
}


// Card pictures that fail to load (a broken link, or the image was removed) get swapped
// for the same "No image" placeholder as cards that never had a picture.
// Only card pictures are swapped: they're the images with a card name as their alt text.
function showNoImage(img) {
  if (!img.alt || img.dataset.noImage) {
    return;
  }
  img.dataset.noImage = "yes";
  const placeholder = document.createElement("div");
  placeholder.className = `${img.className} card-placeholder`.trim();
  placeholder.textContent = "No image";
  img.replaceWith(placeholder);
}

// "error" events don't bubble up, so listen in the capture phase (the "true") to hear them all.
document.addEventListener("error", (event) => {
  if (event.target.tagName === "IMG") {
    showNoImage(event.target);
  }
}, true);

// Pictures that already failed before this script ran.
document.querySelectorAll("img").forEach((img) => {
  if (img.complete && img.naturalWidth === 0) {
    showNoImage(img);
  }
});


// Price drops carousel: glides on its own and loops forever. It pauses while
// you point at it or tab into it, and when you press pause. People who turned on
// "reduce motion" start paused, and can press play if they want it.
const carousel = document.querySelector(".carousel");

if (carousel) {
  const pauseButton = document.querySelector(".carousel-pause");
  const cardCount = carousel.children.length;

  // Copy every card onto the end, so the row can loop with no jump.
  // The copies are hidden from screen readers and skipped by the Tab key.
  Array.from(carousel.children).forEach((card) => {
    const copy = card.cloneNode(true);
    copy.setAttribute("aria-hidden", "true");
    copy.querySelectorAll("a").forEach((link) => {
      link.tabIndex = -1;
    });
    carousel.appendChild(copy);
  });

  // How far the row slides before the copies line up with the start: one full set of cards.
  function loopWidth() {
    return carousel.children[cardCount].offsetLeft - carousel.children[0].offsetLeft;
  }

  // How far one arrow click moves the row: one card plus the gap after it.
  function cardStep() {
    return carousel.children[1].offsetLeft - carousel.children[0].offsetLeft;
  }

    // The glide: on every screen refresh, nudge the row a little to the left.
  const speed = 30; // pixels per second
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let pausedByButton = reduceMotion;
  let pausedByVisitor = false;
  let arrowMoving = false;
  let position = 0;
  let lastTime = null;

  function glide(time) {
    const running = !pausedByButton && !pausedByVisitor && !arrowMoving;

    if (running && lastTime !== null) {
      const seconds = Math.min(time - lastTime, 100) / 1000;
      position += speed * seconds;
      if (position >= loopWidth()) {
        position -= loopWidth();
      }
      carousel.scrollLeft = position;
    } else {
      position = carousel.scrollLeft;
    }

    lastTime = time;
    requestAnimationFrame(glide);
  }

    // Pause while a visitor points at or touches the cards, or tabs into them.
  carousel.addEventListener("pointerenter", () => { pausedByVisitor = true; });
  carousel.addEventListener("pointerleave", () => { pausedByVisitor = false; });
  carousel.addEventListener("focusin", () => { pausedByVisitor = true; });
  carousel.addEventListener("focusout", () => { pausedByVisitor = false; });

  // The pause button shows ❚❚ while the row moves and ▶ while it's paused.
  function showPauseState() {
    pauseButton.setAttribute("aria-pressed", String(pausedByButton));
    pauseButton.textContent = pausedByButton ? "▶" : "❚❚";
  }

  pauseButton.addEventListener("click", () => {
    pausedByButton = !pausedByButton;
    showPauseState();
  });

  showPauseState();

  requestAnimationFrame(glide);

  // The arrows jump one card at a time. That's the "go faster" button.
  let arrowTimer = null;

  document.querySelectorAll(".carousel-button[data-direction]").forEach((button) => {
    button.addEventListener("click", () => {
      const direction = Number(button.dataset.direction);
      const step = cardStep();

      // Near either end, quietly jump one full set first, so there's always room to move.
      if (direction > 0 && carousel.scrollLeft + step >= loopWidth()) {
        carousel.scrollLeft -= loopWidth();
      } else if (direction < 0 && carousel.scrollLeft - step < 0) {
        carousel.scrollLeft += loopWidth();
      }

      arrowMoving = true;
      carousel.scrollBy({ left: direction * step, behavior: reduceMotion ? "auto" : "smooth" });

      clearTimeout(arrowTimer);
      arrowTimer = setTimeout(() => { arrowMoving = false; }, 500);
    });
  });
}


// Header heartbeat: the pulse on the header line glides toward the mouse,
// and drifts back to its spot near the logo when the mouse leaves the header.
// It stays still on touch screens and for people who turned on "reduce motion".
const siteHeader = document.querySelector(".site-header");
const calmMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

if (siteHeader && !calmMotion) {
  const PULSE_WIDTH = 120; // the pulse's width in style.css
  const SPIKE_AT = 64;     // where the big spike sits inside pulse.svg
  let target = null;       // where the mouse wants the spike; null = go home
  let current = null;      // where the pulse is right now, in pixels
  let moving = false;

  // The same spot CSS uses when nothing moves it: 12% along the header.
  function restingSpot() {
    return 0.12 * (siteHeader.clientWidth - PULSE_WIDTH);
  }

  // Each frame, move a little of the way toward the goal, so it glides instead of jumping.
  function glidePulse() {
    if (current === null) {
      current = restingSpot();
    }
    const goal = target === null ? restingSpot() : target;
    current += (goal - current) * 0.12;
    siteHeader.style.setProperty("--pulse-x", `${current}px`);

    if (Math.abs(goal - current) > 0.5) {
      requestAnimationFrame(glidePulse);
    } else {
      moving = false;
      if (target === null) {
        // Home again: hand control back to the CSS, which also handles window resizing.
        siteHeader.style.removeProperty("--pulse-x");
        current = null;
      }
    }
  }

  function startGliding() {
    if (!moving) {
      moving = true;
      requestAnimationFrame(glidePulse);
    }
  }

  siteHeader.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") {
      return;
    }
    const box = siteHeader.getBoundingClientRect();
    target = event.clientX - box.left - SPIKE_AT;
    startGliding();
  });

  siteHeader.addEventListener("pointerleave", () => {
    target = null;
    startGliding();
  });
}


// Phone menu: the ☰ button opens and closes the page links.
const menuToggle = document.getElementById("menu-toggle");

if (menuToggle) {
  const header = menuToggle.closest(".site-header");

  function setMenu(open) {
    header.classList.toggle("menu-open", open);
    menuToggle.setAttribute("aria-expanded", String(open));
    menuToggle.textContent = open ? "✕" : "☰";
  }

  menuToggle.addEventListener("click", () => {
    setMenu(!header.classList.contains("menu-open"));
  });

  // Close it after picking a link, when tapping anywhere outside the header, or with Esc.
  document.getElementById("main-links").addEventListener("click", (event) => {
    if (event.target.closest("a")) {
      setMenu(false);
    }
  });

  document.addEventListener("click", (event) => {
    if (!header.contains(event.target)) {
      setMenu(false);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && header.classList.contains("menu-open")) {
      setMenu(false);
      menuToggle.focus();
    }
  });
}

//Discord commands: shows an example of each in turn or when clicked on.
const commandItems = document.querySelectorAll(".command-list li");
const commandPreviews = document.querySelectorAll(".command-preview");

if (commandItems.length) {
    const commandLayout = document.querySelector(".command-layout");
    let current = 0;
    let paused = false;

    function showCommand(number) {
      current = number;
      commandItems.forEach((item, i) => item.classList.toggle ("is-active", i === number));
      commandPreviews.forEach((preview, i) => preview.classList.toggle("is-active", i === number));
  
    }
  commandItems.forEach((item, i) => {
    item.addEventListener("pointerenter", () => showCommand(i));
    item.addEventListener("click", () => showCommand(i));
  });

  commandLayout.addEventListener("pointerenter", () => { paused = true; });
  commandLayout.addEventListener("pointerleave", () => { paused = false; });

  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    setInterval(() => {
      if (!paused) {
        showCommand((current + 1) % commandItems.length);
      }
    }, 5000);
  }
}

// Sort menus: show the new order as soon as you pick one, without pressing a button.
document.querySelectorAll("select[data-autosubmit]").forEach((menu) => {
  menu.addEventListener("change", () => menu.form.submit());
});
