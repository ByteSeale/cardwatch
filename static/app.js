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