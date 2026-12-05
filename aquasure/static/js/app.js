// Navigation drawer for the ERP on phones (the sidebar is always open on wider screens).
(function () {
  "use strict";

  const toggle = document.querySelector(".app-menu-toggle");
  const menu = document.getElementById("app-menu");
  const closeButton = document.querySelector(".app-menu-close");
  const backdrop = document.querySelector(".app-menu-backdrop");
  if (!toggle || !menu || !closeButton || !backdrop) {
    return;
  }

  // Matches the phone breakpoint in app.css.
  const phone = window.matchMedia("(max-width: 860px)");
  // While the drawer is open, the page behind it can't be focused or used.
  const behind = [
    document.querySelector(".skip-link"),
    document.querySelector(".app-sidebar-head"),
    document.querySelector(".app-topbar"),
    document.getElementById("main"),
  ].filter(Boolean);

  function isOpen() {
    return menu.classList.contains("is-open");
  }

  function setOpen(open) {
    menu.classList.toggle("is-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    backdrop.hidden = !open;
    document.documentElement.classList.toggle("app-menu-open", open);
    behind.forEach(function (element) {
      element.inert = open;
    });
  }

  function closeAndReturnFocus() {
    setOpen(false);
    toggle.focus();
  }

  // Without this script the menu stays open below the logo, so nobody is ever locked out of it.
  menu.classList.add("is-drawer");
  toggle.hidden = false;
  setOpen(false);

  toggle.addEventListener("click", function () {
    setOpen(true);
    closeButton.focus();
  });
  closeButton.addEventListener("click", closeAndReturnFocus);
  backdrop.addEventListener("click", closeAndReturnFocus);

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && isOpen()) {
      closeAndReturnFocus();
    }
  });

  // The drawer only exists on phones; close it if the screen widens, or the page would stay inert.
  phone.addEventListener("change", function () {
    if (!phone.matches && isOpen()) {
      setOpen(false);
    }
  });
})();
