import { $ } from "./dom.js";

const loader = $("#loader");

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

export const toast = (message, type = "info") => {
  const element = document.createElement("div");
  element.className = `toast ${type}`;
  element.textContent = message;
  $("#toast-region").append(element);
  window.setTimeout(() => element.remove(), 4200);
};

export const withLoader = async (work) => {
  loader.hidden = false;
  try { return await work(); }
  finally { loader.hidden = true; }
};

export const confirmAction = (message) => new Promise((resolve) => {
  const dialog = $("#confirm-dialog");
  if (dialog.open) return resolve(false);
  $("#confirm-message").textContent = message;
  dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  dialog.showModal();
});
