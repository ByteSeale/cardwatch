// Our own confirm pop-up. Any form with a data-confirm="..." message uses it.
// An optional data-confirm-button="..." changes the red button's label.
const dialog = document.getElementById("confirm-dialog");
const dialogMessage = document.getElementById("confirm-message");
const confirmButton = document.getElementById("confirm-button");
let pendingForm = null;

document.addEventListener("submit", (event) => {
  const form = event.target;
  const message = form.dataset.confirm;
  if (!dialog || !message || form.dataset.confirmed === "yes") {
    return;
  }

  event.preventDefault();
  pendingForm = form;
  dialogMessage.textContent = message;
  confirmButton.textContent = form.dataset.confirmButton || "Remove";
  dialog.returnValue = "";
  dialog.showModal();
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

