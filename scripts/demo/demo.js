/* For the read-only copy only. The application does not load this file. */
"use strict";

// The chosen theme, kept in this browser. Light unless someone asked for dark.
(() => {
  const KEY = "proof-before-autonomy-theme";
  const button = document.querySelector("[data-demo-theme]");
  const saved = () => {
    try {
      return window.localStorage.getItem(KEY);
    } catch {
      return null; // Storage can be blocked. The button still works for this page.
    }
  };
  const use = (theme) => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="color-scheme"]').content = theme;
    button.lastElementChild.textContent = theme === "dark" ? "Light theme" : "Dark theme";
  };
  use(saved() === "dark" ? "dark" : "light");
  button.hidden = false;
  button.addEventListener("click", () => {
    const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    use(theme);
    try {
      window.localStorage.setItem(KEY, theme);
    } catch {
      // Nothing to do. The page has already changed.
    }
  });
})();

// Every answer was worked out in advance, so a form only has to open the right page.
for (const form of document.querySelectorAll("[data-demo-go]")) {
  for (const button of form.querySelectorAll("button")) button.disabled = false;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const chosen = new FormData(form);
    window.location.href = form.dataset.demoGo.replace(/\{(\w+)\|?(\w*)\}/g,
      (_, name, none) => encodeURIComponent(chosen.get(name) || none));
  });
}
