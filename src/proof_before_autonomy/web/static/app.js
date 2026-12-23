/* Conveniences only. Every page works with this file missing. */
"use strict";

// Tooltips for anything with data-tip. A short pause on hover, none on keyboard focus.
// The pointer may move onto the tooltip, and Escape hides it.
const tooltip = (() => {
  const tip = document.createElement("div");
  tip.id = "tooltip";
  tip.className = "tooltip";
  tip.setAttribute("role", "tooltip");
  tip.popover = "manual"; // Shows above everything, including a full-screen section.
  document.body.append(tip);
  let owner = null;
  let timer = 0;

  const hide = () => {
    window.clearTimeout(timer);
    owner?.removeAttribute("aria-describedby");
    owner = null;
    if (tip.matches(":popover-open")) tip.hidePopover();
  };
  const show = (target) => {
    hide();
    owner = target;
    tip.textContent = target.dataset.tip;
    target.setAttribute("aria-describedby", tip.id);
    tip.showPopover();
    const box = target.getBoundingClientRect();
    const rightmost = document.documentElement.clientWidth - tip.offsetWidth - 8;
    const below = box.bottom + 6;
    const fits = below + tip.offsetHeight < window.innerHeight;
    tip.style.left = `${Math.max(8, Math.min(box.left, rightmost))}px`;
    tip.style.top = `${fits ? below : box.top - tip.offsetHeight - 6}px`;
  };
  const later = (action, delay) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(action, delay);
  };
  const near = (node) => node && (owner?.contains(node) || tip.contains(node));

  document.addEventListener("pointerover", (event) => {
    if (event.pointerType !== "mouse") return; // A tap should act, not explain.
    if (near(event.target)) return window.clearTimeout(timer);
    const target = event.target.closest?.("[data-tip]");
    if (target) later(() => show(target), owner ? 0 : 350);
    else if (owner) later(hide, 150);
    else window.clearTimeout(timer);
  });
  document.addEventListener("focusin", (event) => {
    const target = event.target.closest?.("[data-tip]");
    if (target?.matches(":focus-visible")) show(target);
  });
  document.addEventListener("focusout", hide);
  document.addEventListener("pointerdown", hide);
  document.addEventListener("scroll", hide, { passive: true });
  document.addEventListener("keydown", (event) => event.key === "Escape" && hide());
  return { hide };
})();

// Say something to screen readers after the page has settled. Text already on the page
// when it loads is not announced.
const announce = (() => {
  const region = document.createElement("p");
  region.className = "sr";
  region.setAttribute("role", "status");
  document.body.append(region);
  return (words) => window.setTimeout(() => { region.textContent = words; }, 150);
})();

// Open a badge's explanation next to the badge instead of mid-screen.
document.addEventListener("toggle", (event) => {
  const panel = event.target;
  if (event.newState !== "open" || !panel.classList?.contains("explain")) return;
  tooltip.hide();
  const badge = document.querySelector(`[popovertarget="${panel.id}"]`);
  if (!badge) return;
  const box = badge.getBoundingClientRect();
  const rightmost = document.documentElement.clientWidth - panel.offsetWidth - 8;
  panel.style.margin = "0";
  panel.style.left = `${Math.max(8, Math.min(box.left, rightmost))}px`;
  const below = box.bottom + 6;
  const fits = below + panel.offsetHeight < window.innerHeight;
  panel.style.top = `${fits ? below : Math.max(8, box.top - panel.offsetHeight - 6)}px`;
}, true);

// Full screen for the evidence map and the trace. Hidden where it is not available.
for (const button of document.querySelectorAll("[data-expand]")) {
  const section = button.closest("section");
  if (!section.requestFullscreen) continue;
  button.hidden = false;
  button.addEventListener("click", () =>
    document.fullscreenElement ? document.exitFullscreen() : section.requestFullscreen());
  section.addEventListener("fullscreenchange", () => {
    button.lastElementChild.textContent = document.fullscreenElement ? "Exit full screen" : "Full screen";
    button.focus();
  });
}

// Open a folded section when a link points inside it.
const reveal = () => {
  const target = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (!target) return;
  let folded = target.closest("details:not([open])");
  if (!folded) return;
  for (; folded; folded = folded.parentElement.closest("details:not([open])")) folded.open = true;
  target.scrollIntoView();
};
window.addEventListener("hashchange", reveal);
document.addEventListener("click", (event) => {
  // Following the same link twice does not change the address, so check again.
  if (event.target.closest?.('a[href^="#"]')) window.setTimeout(reveal);
});
reveal();

// Denying needs criteria, so show them as soon as Deny is chosen.
document.addEventListener("change", (event) => {
  if (event.target.matches('input[name="decision"][value="DENY"]')) {
    document.getElementById("criteria-behind")?.setAttribute("open", "");
  }
});

// Keep your place. A form reloads the page, so remember what was clicked, where it was on
// screen and which sections were open. Put all of it back before the new page is drawn.
const PLACE = "pba-place";
const folds = () => [...document.querySelectorAll("main details")].map((fold) => {
  const parent = fold.closest("[id]");
  const name = fold.id || fold.querySelector("summary [id]")?.id
    || `${parent.id}:${[...parent.querySelectorAll("details")].indexOf(fold)}`;
  return [name, fold];
});
const remember = (form) => {
  const action = new URL(form.getAttribute("action"), window.location.href);
  const kept = form.closest("[data-keep]");
  const place = {
    from: window.location.pathname,
    action: action.pathname,
    at: Date.now(),
    scroll: window.scrollY,
    kept: kept?.dataset.keep,
    top: kept?.getBoundingClientRect().top,
    open: folds().map(([name, fold]) => [name, fold.open]),
  };
  window.sessionStorage.setItem(PLACE, JSON.stringify(place));
  // The fragment is for pages without this script. Here it would cause a jump.
  if (action.hash) form.setAttribute("action", action.pathname + action.search);
};
(() => {
  const place = JSON.parse(window.sessionStorage.getItem(PLACE) ?? "null");
  window.sessionStorage.removeItem(PLACE);
  const error = document.getElementById("form-error");
  const here = window.location.pathname;
  // A refused form shows at its own address, one step below the page it belongs to.
  const same = place && (here === place.from || `${place.action}/`.startsWith(`${here}/`));
  if (same && Date.now() - place.at < 60000) {
    const open = new Map(place.open);
    for (const [name, fold] of folds()) if (open.has(name)) fold.open = open.get(name);
    const scroll = (top) => window.scrollTo({ top, behavior: "instant" });
    scroll(place.scroll);
    const kept = place.kept && document.querySelector(`[data-keep="${CSS.escape(place.kept)}"]`);
    if (kept) {
      const off = () => kept.getBoundingClientRect().top - place.top;
      scroll(window.scrollY + off());
      if (Math.abs(off()) > 1) scroll(place.scroll); // A sticky panel does not follow the scroll.
      // Keyboard and screen reader users continue from the same spot.
      kept.tabIndex = -1;
      if (!error) kept.focus({ preventScroll: true });
    }
  }
  if (error) {
    // Take the reader to the message, and scroll only if it is out of sight.
    error.tabIndex = -1;
    error.focus({ preventScroll: true });
    const box = error.getBoundingClientRect();
    if (box.top < 0 || box.bottom > window.innerHeight) error.scrollIntoView({ block: "center", behavior: "instant" });
  }
})();

// Confirmations float over the page until dismissed. A refresh does not repeat them.
(() => {
  const notice = document.getElementById("notice");
  if (!notice) return;
  announce(notice.innerText.trim());
  const address = new URL(window.location.href);
  address.searchParams.delete("notice");
  window.history.replaceState(window.history.state, "", address);
  const dismiss = () => {
    if (!notice.isConnected) return;
    if (notice.contains(document.activeElement)) document.getElementById("main").focus({ preventScroll: true });
    notice.remove();
    tooltip.hide();
  };
  notice.querySelector("a").addEventListener("click", (event) => {
    event.preventDefault();
    dismiss();
  });
  document.addEventListener("keydown", (event) => event.key === "Escape" && dismiss());
})();

// Show that a click was received, and stop a second click from repeating it.
const release = () => {
  for (const button of document.querySelectorAll('button[aria-busy="true"]')) button.removeAttribute("aria-busy");
  document.querySelector(".toast.working")?.remove();
};
document.addEventListener("submit", (event) => {
  const form = event.target;
  const button = event.submitter;
  if (!button || event.defaultPrevented) return;
  if (button.getAttribute("aria-busy") === "true") {
    event.preventDefault();
    return;
  }
  button.setAttribute("aria-busy", "true");
  remember(form);
  if (form.dataset.busy) {
    document.getElementById("notice")?.remove();
    const working = document.createElement("p");
    working.className = "toast working info";
    working.textContent = `${form.dataset.busy}...`;
    document.body.append(working);
    announce(working.textContent);
  } else {
    // Downloads do not leave the page, so release the button again.
    window.setTimeout(release, 4000);
  }
});
// Going back can restore a page exactly as it was left, busy button included.
window.addEventListener("pageshow", (event) => event.persisted && release());

// P and F choose a label, unless the person is typing.
(() => {
  const form = document.querySelector("[data-label-keys]");
  if (!form) return;
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target.matches("textarea, select, input:not([type=radio])")) return;
    const value = { p: "PASS", f: "FAIL" }[event.key.toLowerCase()];
    if (!value) return;
    const choice = form.querySelector(`input[name="label"][value="${value}"]`);
    choice.checked = true;
    choice.focus();
  });
})();
