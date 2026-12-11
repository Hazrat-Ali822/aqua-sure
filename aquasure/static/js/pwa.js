// Installable app and offline use for the ERP (see docs/offline-design.md, phase 1).
// Registers the service worker, saves the main pages for offline use, shows the connection
// state, and stops an entry from being lost when it is sent without a connection.
(function () {
  "use strict";

  if (!("serviceWorker" in navigator) || !window.isSecureContext) {
    return;
  }

  const script = document.currentScript;
  const workerUrl = (script && script.dataset.worker) || "/app/sw.js";
  const scope = (script && script.dataset.scope) || "/app/";
  const offlineUrl = (script && script.dataset.offlinePage) || "/app/offline/";
  const loginPath = "/app/login/";
  const logoutPath = "/app/logout/";

  const SAVED_KEY = "aquasure.pagesSavedAt";
  // Saved pages are refreshed at most this often, so the sign-in does not trigger a download each time.
  const REFRESH_AFTER_MS = 6 * 60 * 60 * 1000;

  // ---- A small status line, fixed at the bottom of the screen -----------------------------
  let statusBox = null;
  let statusTimer = null;

  function showStatus(text, seconds) {
    if (!statusBox) {
      statusBox = document.createElement("div");
      statusBox.className = "sync-status";
      statusBox.setAttribute("role", "status");
      document.body.appendChild(statusBox);
    }
    window.clearTimeout(statusTimer);
    statusBox.textContent = text;
    statusBox.hidden = false;
    if (seconds) {
      statusTimer = window.setTimeout(function () {
        statusBox.hidden = true;
      }, seconds * 1000);
    }
  }

  function showConnectionState() {
    if (navigator.onLine) {
      if (statusBox && statusBox.dataset.state === "offline") {
        statusBox.dataset.state = "";
        showStatus("Back online.", 4);
      }
    } else {
      showStatus("You are offline. Pages saved on this device still open.");
      statusBox.dataset.state = "offline";
    }
  }

  // ---- Saving pages for offline use -------------------------------------------------------
  function menuPages() {
    const hrefs = new Set([window.location.pathname]);
    document.querySelectorAll(".app-sidebar a[href^='" + scope + "']").forEach(function (link) {
      const url = new URL(link.href);
      if (url.origin === window.location.origin && url.pathname !== logoutPath && url.pathname !== loginPath) {
        hrefs.add(url.pathname + url.search);
      }
    });
    return Array.from(hrefs);
  }

  function ownFiles() {
    const urls = [];
    document.querySelectorAll("link[rel='stylesheet'], script[src]").forEach(function (element) {
      const address = element.href || element.src;
      if (address && new URL(address).origin === window.location.origin) {
        urls.push(address);
      }
    });
    return urls;
  }

  async function savePages(registration) {
    const worker = registration.active;
    if (worker) {
      worker.postMessage({ type: "precache", urls: ownFiles().concat([offlineUrl]) });
    }
    const last = Number(window.localStorage.getItem(SAVED_KEY) || 0);
    const pages = menuPages();
    // Only where the menu exists: that is, signed in and on an ERP page.
    if (pages.length < 2 || Date.now() - last < REFRESH_AFTER_MS || !navigator.onLine) {
      return;
    }
    let done = 0;
    for (const href of pages) {
      if (!navigator.onLine) {
        return;
      }
      try {
        await fetch(href, { credentials: "same-origin", headers: { "X-Offline-Warm": "1" } });
      } catch (error) {
        return;
      }
      done += 1;
      showStatus("Saving pages for offline use… " + done + " of " + pages.length);
    }
    window.localStorage.setItem(SAVED_KEY, String(Date.now()));
    showStatus("Ready to work offline.", 5);
  }

  // ---- Forms ----------------------------------------------------------------------------
  document.addEventListener(
    "submit",
    function (event) {
      const form = event.target;
      if (!(form instanceof HTMLFormElement) || form.method.toLowerCase() !== "post") {
        return;
      }
      const path = new URL(form.action, window.location.href).pathname;
      if (path === logoutPath) {
        window.localStorage.removeItem(SAVED_KEY); // the service worker deletes the saved pages itself
        return;
      }
      if (navigator.onLine) {
        return;
      }
      // Keep the page and everything typed in it; saving it for later comes in the next update.
      event.preventDefault();
      let notice = form.querySelector(".offline-notice");
      if (!notice) {
        notice = document.createElement("div");
        notice.className = "alert alert-error offline-notice";
        notice.setAttribute("role", "alert");
        form.insertBefore(notice, form.firstChild);
      }
      notice.textContent =
        "You are offline, so this was not sent. Everything you typed is still here: press the button again when the internet is back.";
      notice.scrollIntoView({ block: "center" });
    },
    true
  );

  // ---- Start ------------------------------------------------------------------------------
  if (window.location.pathname === loginPath) {
    window.localStorage.removeItem(SAVED_KEY); // signed out or expired: the next sign-in saves the pages again
  }

  navigator.serviceWorker
    .register(workerUrl, { scope: scope })
    .then(function () {
      return navigator.serviceWorker.ready;
    })
    .then(function (registration) {
      // Wait a moment so saving pages never slows the page the user came for.
      window.setTimeout(function () {
        savePages(registration);
      }, 3000);
      window.addEventListener("online", function () {
        showConnectionState();
        savePages(registration);
      });
    })
    .catch(function () {
      /* No service worker (private window, blocked): the ERP works online as before. */
    });

  window.addEventListener("offline", showConnectionState);
  if (!navigator.onLine) {
    showConnectionState();
  }
})();
