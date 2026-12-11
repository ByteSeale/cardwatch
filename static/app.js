// Our own confirm pop-up. Any form with a data-confirm="..." message uses it.
const dialog = document.getElementById("confirm-dialog");
const dialogMessage = document.getElementById("confirm-message");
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

    document.getElementById("bulk-select-all").addEventListener("click", () => {
    checkboxes.forEach((box) => { box.checked = true; });
    updateBulkBar();
  });

  document.getElementById("bulk-clear").addEventListener("click", () => {
    checkboxes.forEach((box) => { box.checked = false; });
    updateBulkBar();
  });
}