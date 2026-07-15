import { $ } from "./dom.js";

export const authState = {
  isAdmin: document.body.dataset.adminAuthenticated === "true"
};

export const setAdminAuthenticated = (isAdmin) => {
  authState.isAdmin = isAdmin;
  document.body.dataset.adminAuthenticated = String(isAdmin);
  const existingBadge = $(".admin-identity-badge");
  if (!isAdmin) {
    existingBadge?.remove();
    return;
  }
  if (existingBadge) return;
  const badge = document.createElement("span");
  badge.className = "admin-identity-badge";
  badge.textContent = "מנהל";
  $(".brand-identity").append(badge);
};

// Promotes the toast region into the top layer so toasts render above any
// open <dialog> modal (and its blurred backdrop) instead of behind it. Called
// on every toast so the region re-enters the top layer above a dialog that
// opened after a previous toast.
const raiseToastRegion = (region) => {
  if (typeof region.showPopover !== "function") return;
  try {
    region.hidePopover();
  } catch (_error) {
    // Was not open — nothing to lower first.
  }
  try {
    region.showPopover();
  } catch (_error) {
    // Popover unsupported/blocked — toasts still show, just at page level.
  }
};

export const toast = (message, type = "info") => {
  const region = $("#toast-region");
  const element = document.createElement("div");
  element.className = `toast ${type}`;
  element.textContent = message;
  region.append(element);
  raiseToastRegion(region);
  window.setTimeout(() => {
    element.remove();
    if (
      typeof region.hidePopover === "function"
      && !region.querySelector(".toast")
    ) {
      try {
        region.hidePopover();
      } catch (_error) {
        // Already hidden — safe to ignore.
      }
    }
  }, 4200);
};

export const confirmAction = (message) => new Promise((resolve) => {
  const dialog = $("#confirm-dialog");
  if (dialog.open) return resolve(false);
  $("#confirm-message").textContent = message;
  dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  dialog.showModal();
});
