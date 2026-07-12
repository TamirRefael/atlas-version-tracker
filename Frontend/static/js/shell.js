import { $, $$ } from "./dom.js";

export const initShell = () => {
  const root = document.documentElement;
  const savedTheme = localStorage.getItem("atlas-theme");
  if (savedTheme) root.dataset.theme = savedTheme;
  const updateThemeAssets = () => {
    const dark = root.dataset.theme === "dark";
    $("#theme-toggle").textContent = dark ? "☀" : "☾";
    $$("[data-theme-favicon]").forEach((link) => {
      link.href = dark ? link.dataset.darkHref : link.dataset.lightHref;
    });
  };
  updateThemeAssets();
  $("#theme-toggle").addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem("atlas-theme", root.dataset.theme);
    updateThemeAssets();
  });
  $(".mobile-menu").addEventListener("click", (event) => {
    const open = $(".main-nav").classList.toggle("open");
    event.currentTarget.setAttribute("aria-expanded", String(open));
  });
  $$(".modal-close").forEach((button) => button.addEventListener("click", () => button.closest("dialog").close()));
};
