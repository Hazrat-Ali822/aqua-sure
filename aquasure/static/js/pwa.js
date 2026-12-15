// Installable app and offline use for the ERP (see docs/offline-design.md).
// Registers the service worker, saves the main pages for offline use, shows the connection state,
// and keeps an entry that cannot be sent right now on this device until the server can take it
// (phase 2: the queue itself is apps/offline/outbox.js; the list is static/js/waiting.js).
(function () {
  "use strict";

  if (!("serviceWorker" in navigator) || !window.isSecureContext) {
    return;
  }

  const script = document.currentScript;
  const data = (script && script.dataset) || {};
  const workerUrl = data.worker || "/app/sw.js";
  const scope = data.scope || "/app/";
  const offlineUrl = data.offlinePage || "/app/offline/";
  const waitingUrl = data.waitingPage || "/app/waiting/";
  const waitingScript = data.waitingScript || ""; // used on one page only, but needed when that page is opened offline
  const sessionUrl = data.sessionUrl || "/app/offline/session/";
  const userId = data.userId || ""; // empty on the sign-in page
  const loginPath = "/app/login/";
  const logoutPath = "/app/logout/";
  const outbox = window.AquaOutbox;

  const SAVED_KEY = "aquasure.pagesSavedAt.v5";
  // Saved pages are refreshed at most this often, so the sign-in does not trigger a download each time.
  const REFRESH_AFTER_MS = 60 * 60 * 1000;
  // Set when the device was offline or the server could not be reached. The next time the server answers, the
  // saved pages are refreshed at once instead of waiting for the hour to pass.
  const BEHIND_KEY = "aquasure.pagesBehind.v1";
  const RETURN_CHECK_MS = 60 * 1000;
  // The pages of the loads a salesman is out with change as the office plans orders and loads move on,
  // so they are saved again much sooner, and at once when the list of them changes.
  const FIELD_KEY = "aquasure.fieldPagesSavedAt.v3";
  const FIELD_LIST_KEY = "aquasure.fieldPages.v3";
  const FIELD_REFRESH_AFTER_MS = 10 * 60 * 1000;
  const SYNC_TAG = "aquasure-outbox";
  // Asking the server "who is signed in" before a form is sent. A busy server on a small hosting plan can take
  // several seconds, and that is not a server that is away: after SLOW_MS the person is told it is being waited
  // for, and only after PROBE_MS with no answer does the entry count as having no connection. With no connection
  // at all the question fails at once, so this wait is only ever spent on a slow line or a slow server.
  const SLOW_MS = 5000;
  const PROBE_MS = 20000;
  const FIRST_RETRY_MS = 15 * 1000;
  const LAST_RETRY_MS = 5 * 60 * 1000;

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

  // ---- When the saved pages were last refreshed ----------------------------------------------
  let readyRegistration = null;
  let refreshing = false;

  function isBehind() {
    return window.localStorage.getItem(BEHIND_KEY) === "1";
  }

  function markBehind() {
    window.localStorage.setItem(BEHIND_KEY, "1");
    showSavedState();
  }

  // The line in the profile menu (and in the phone menu): when the menu pages were last refreshed, and the
  // "Refresh now" button. Saving itself is quiet; this line is where somebody who wants to know looks.
  function showSavedState() {
    const last = Number(window.localStorage.getItem(SAVED_KEY) || 0);
    const when = new Date(last).toLocaleString("en-GB", {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
    document.querySelectorAll("[data-saved-state]").forEach(function (box) {
      if (!last) {
        box.hidden = true; // no completed refresh yet: nothing true to say
        return;
      }
      box.hidden = false;
      box.querySelector("[data-saved-text]").textContent = refreshing
        ? "Refreshing the saved pages…"
        : (navigator.onLine && !isBehind() ? "Saved pages updated " : "Showing the pages saved ") + when;
      box.querySelector("[data-refresh-now]").disabled = refreshing || !navigator.onLine;
    });
  }

  // One refresh at a time, even with several tabs or windows open.
  function exclusively(work) {
    if (navigator.locks && navigator.locks.request) {
      return navigator.locks.request("aquasure-refresh", { ifAvailable: true }, function (lock) {
        return lock ? work() : false;
      });
    }
    return work();
  }

  // What a page asked for in the background came back as:
  //   "away"   nobody is home: the worker answered from its saved copies (it says so in a header), or the
  //            server's front door answered 502, 503 or 504 (also what the worker says with no copy to give);
  //            the refresh stops and the device counts as behind;
  //   "failed" the server answered but could not build this page (404, 500...): that page keeps its old
  //            copy and the refresh goes on, so one bad page cannot keep every other one from being refreshed;
  //   "fresh"  the page was refreshed.
  function answerFor(response) {
    if (response.headers.get("X-From-Saved-Copy") || [502, 503, 504].indexOf(response.status) !== -1) {
      return "away";
    }
    return response.ok ? "fresh" : "failed";
  }

  // ---- Saving pages for offline use -------------------------------------------------------
  // The sidebar shows only the sections; the server lists every page the user may open on the menu itself.
  function menuPages() {
    const hrefs = new Set([window.location.pathname]);
    const menu = document.querySelector("[data-menu-pages]");
    (menu ? menu.getAttribute("data-menu-pages").split(" ") : []).forEach(function (path) {
      if (path.indexOf(scope) === 0 && path !== logoutPath && path !== loginPath) {
        hrefs.add(path);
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
    if (waitingScript) {
      urls.push(new URL(waitingScript, window.location.href).href);
    }
    return urls;
  }

  // The pages where something new is entered are one click from the menu, so they are asked for by name.
  async function formPages(already) {
    try {
      const response = await fetch(sessionUrl + "?forms=1", { credentials: "same-origin", cache: "no-store" });
      const info = await response.json();
      return (info.form_pages || []).filter(function (path) {
        return !already.includes(path);
      });
    } catch (error) {
      return [];
    }
  }

  // Saves the menu pages again when they are due, when the device was behind (offline, or the server could
  // not be reached) or when asked to (``force``). True when every page was refreshed from the server.
  async function savePages(registration, force) {
    const worker = registration.active;
    if (worker) {
      worker.postMessage({ type: "precache", urls: ownFiles().concat([offlineUrl]) });
    }
    const last = Number(window.localStorage.getItem(SAVED_KEY) || 0);
    let pages = menuPages();
    // Only where the menu exists: that is, signed in and on an ERP page.
    if (pages.length < 2 || !navigator.onLine) {
      return false;
    }
    if (!force && !isBehind() && Date.now() - last < REFRESH_AFTER_MS) {
      return false;
    }
    return exclusively(async function () {
      refreshing = true;
      showSavedState();
      try {
        pages = pages.concat(await formPages(pages));
        let failed = 0;
        for (const href of pages) {
          if (!navigator.onLine) {
            return false;
          }
          const answer = answerFor(await fetch(href, { credentials: "same-origin", headers: { "X-Offline-Warm": "1" } }));
          if (answer === "away") {
            markBehind();
            return false;
          }
          failed += answer === "failed" ? 1 : 0;
        }
        window.localStorage.setItem(SAVED_KEY, String(Date.now()));
        window.localStorage.removeItem(BEHIND_KEY);
        // Saving goes on in the background without a word on the page; the profile menu says when it last
        // finished. Only a first save on this device, and a save that missed pages, are said out loud.
        if (failed) {
          showStatus("Ready to work offline. " + failed + " of the pages could not be refreshed.", 8);
        } else if (!last) {
          showStatus("Ready to work offline.", 5);
        }
        return true;
      } catch (error) {
        markBehind();
        return false;
      } finally {
        refreshing = false;
        showSavedState();
      }
    });
  }

  // Both kinds of saved pages, then the loads' pages. ``force`` skips the waiting times ("Refresh now").
  async function refreshAll(force) {
    if (!readyRegistration) {
      return false;
    }
    if (await wipedSinceSaved()) {
      forgetSaved(); // the worker deleted the saved pages: do not go by the time they were saved
      showSavedState();
    }
    const behind = isBehind();
    const menuDone = await savePages(readyRegistration, force);
    await saveFieldPages(force || behind);
    return menuDone;
  }

  // The worker deletes the saved pages when the server was not reached for too long, and notes the time in its
  // own cache (WIPED_URL there). True when that was after the pages were last saved.
  async function wipedSinceSaved() {
    const last = Number(window.localStorage.getItem(SAVED_KEY) || 0);
    try {
      for (const name of await window.caches.keys()) {
        if (name.indexOf("aquasure-static-") === 0) {
          const entry = await (await window.caches.open(name)).match("/app/offline/wiped-at/");
          if (entry && Number(await entry.text()) > last) {
            return true;
          }
        }
      }
    } catch (error) {
      /* No access to the cache: carry on as before. */
    }
    return false;
  }

  function forgetSaved() {
    window.localStorage.removeItem(SAVED_KEY);
    window.localStorage.removeItem(FIELD_KEY);
    window.localStorage.removeItem(FIELD_LIST_KEY);
  }

  // The device lock (static/js/lock.js) gave up on a PIN that was tried too often: the pages saved on this device
  // go, as they do on signing out.
  window.addEventListener("aquasure:wipe", function () {
    forgetSaved();
    if (navigator.serviceWorker.controller) {
      navigator.serviceWorker.controller.postMessage({ type: "clear" });
    }
  });

  // The worker keeps the time the server last answered; it deletes the saved pages when that is too long ago.
  // Pages it loads itself are noticed by the worker, so this is for answers it does not see (the session
  // question and the sending of kept entries).
  function tellServerAnswered() {
    if (navigator.serviceWorker.controller) {
      navigator.serviceWorker.controller.postMessage({ type: "contact" });
    }
  }

  // A salesman's delivery forms are not in the menu: one for spot deliveries and one for each pre-booked
  // order. The server names the ones for the loads this person is on the road with.
  async function saveFieldPages(force) {
    if (!navigator.onLine || !userId) {
      return;
    }
    let paths;
    try {
      const response = await fetch(sessionUrl + "?field=1", { credentials: "same-origin", cache: "no-store" });
      paths = (await response.json()).field_pages || [];
    } catch (error) {
      return;
    }
    const listed = JSON.stringify(paths);
    const changed = listed !== window.localStorage.getItem(FIELD_LIST_KEY);
    const last = Number(window.localStorage.getItem(FIELD_KEY) || 0);
    if (!force && !changed && Date.now() - last < FIELD_REFRESH_AFTER_MS) {
      return;
    }
    for (const href of paths) {
      if (!navigator.onLine) {
        return;
      }
      try {
        const response = await fetch(href, { credentials: "same-origin", headers: { "X-Offline-Warm": "1" } });
        if (answerFor(response) === "away") {
          markBehind();
          return;
        }
      } catch (error) {
        markBehind();
        return;
      }
    }
    window.localStorage.setItem(FIELD_LIST_KEY, listed);
    window.localStorage.setItem(FIELD_KEY, String(Date.now()));
    if (changed && paths.length) {
      showStatus("Your load and delivery pages are saved for offline use.", 5);
    }
  }

  // ---- Dates on a saved copy ----------------------------------------------------------------
  // A form page pre-fills "today" when the server builds it. On a copy saved yesterday that date is
  // wrong, so a date that is still the day the copy was saved is moved to today on this device.
  function pad(number) {
    return (number < 10 ? "0" : "") + number;
  }

  function dayOf(date) {
    return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
  }

  function fixDates() {
    const savedAt = new Date(document.body.dataset.offlineCopy || "");
    if (Number.isNaN(savedAt.getTime())) {
      return; // not a saved copy
    }
    const savedDay = dayOf(savedAt);
    const today = dayOf(new Date());
    if (savedDay === today) {
      return;
    }
    document.querySelectorAll("input[type='date']").forEach(function (input) {
      if (input.value === savedDay) {
        input.value = today;
      }
    });
  }

  // ---- Entries kept on this device ----------------------------------------------------------
  function formTitle() {
    const heading = document.querySelector("h1");
    return ((heading && heading.textContent) || document.title).replace(/\s+/g, " ").trim();
  }

  // ---- One-time keys on a saved copy ----------------------------------------------------------
  // Some forms carry a hidden key so that a double tap cannot save the same thing twice. A saved copy holds
  // the key of the page it was saved from, and that page may have been sent already. A form sent with a key
  // that was used is taken for a repeat: the server answers with the first record and the new one is lost
  // without a word. So a saved copy is given new keys when it opens, and a form kept on the device gets a
  // new one after it is cleared. (The server also uses the entry's own number as the key of a kept entry.)
  // The names must be the same as ENTRY_KEY_FIELDS in apps/offline/middleware.py; a test checks it.
  const KEY_FIELDS = ["submission_key", "completion_key"];

  function newKeys(root) {
    KEY_FIELDS.forEach(function (name) {
      root.querySelectorAll("input[name='" + name + "']").forEach(function (input) {
        input.value = window.crypto.randomUUID();
      });
    });
  }

  // The values typed, in the order of the form, for the "Waiting to send" list.
  function summaryOf(form) {
    const items = [];
    for (const control of form.elements) {
      if (!control.name || control.disabled || ["hidden", "submit", "button", "reset"].includes(control.type)) {
        continue;
      }
      let value;
      if (control.tagName === "SELECT") {
        // An empty choice reads "Choose a ...": that is not something somebody picked.
        value = control.value && control.selectedOptions.length ? control.selectedOptions[0].textContent.trim() : "";
      } else if (control.type === "checkbox" || control.type === "radio") {
        value = control.checked ? "Yes" : "";
      } else {
        value = control.value.trim();
      }
      if (!value) {
        continue;
      }
      const label = control.labels && control.labels[0] ? control.labels[0].textContent.replace(/\s*\*\s*$/, "").trim() : "";
      items.push(label ? label + ": " + value : value);
      if (items.length === 6) {
        break;
      }
    }
    return items;
  }

  // What the form would send, without its security token: a fresh one is used when it is sent.
  function fieldsOf(form, submitter) {
    const pairs = [];
    new FormData(form).forEach(function (value, name) {
      if (typeof value === "string" && name !== "csrfmiddlewaretoken") {
        pairs.push([name, value]);
      }
    });
    if (submitter && submitter.name) {
      pairs.push([submitter.name, submitter.value]);
    }
    return pairs;
  }

  function showFormNotice(form, kind, text) {
    let notice = form.querySelector(".offline-notice");
    if (!notice) {
      notice = document.createElement("div");
      form.insertBefore(notice, form.firstChild);
    }
    notice.className = "alert alert-" + kind + " offline-notice";
    notice.setAttribute("role", kind === "error" ? "alert" : "status");
    notice.textContent = text + " ";
    if (kind === "success") {
      const link = document.createElement("a");
      link.href = waitingUrl;
      link.textContent = "See what is waiting";
      notice.appendChild(link);
    }
    notice.scrollIntoView({ block: "center" });
  }

  // Is the server there, and is the person who opened this page still signed in? ``onSlow`` is called once when
  // the answer takes longer than SLOW_MS.
  async function serverState(onSlow) {
    if (!navigator.onLine) {
      markBehind();
      return "unreachable";
    }
    const controller = new AbortController();
    const timer = window.setTimeout(function () {
      controller.abort();
    }, PROBE_MS);
    const slowTimer = onSlow ? window.setTimeout(onSlow, SLOW_MS) : 0;
    try {
      const response = await fetch(sessionUrl, { credentials: "same-origin", cache: "no-store", signal: controller.signal });
      if (!response.ok) {
        markBehind();
        return "unreachable";
      }
      const info = await response.json();
      tellServerAnswered();
      return String(info.user_id || "") === userId ? "ready" : "signed-out";
    } catch (error) {
      markBehind();
      return "unreachable";
    } finally {
      window.clearTimeout(timer);
      window.clearTimeout(slowTimer);
    }
  }

  // A field named like one of the form's own properties hides that property: on a form with a field called
  // "method" (the payment method) the form's method property is that field, and a field called "reset"
  // replaces the reset function. So the form is only asked through its attributes and the built-in functions.
  const formFunctions = HTMLFormElement.prototype;

  // Let the form go to the server the ordinary way.
  function release(form, submitter) {
    form.dataset.released = "1";
    if (formFunctions.requestSubmit) {
      formFunctions.requestSubmit.call(form, submitter || undefined);
    } else {
      formFunctions.submit.call(form);
    }
  }

  async function keepOrSend(form, submitter, path) {
    if (form.dataset.busy) {
      return;
    }
    form.dataset.busy = "1";
    const state = await serverState(function () {
      showFormNotice(form, "info", "The server is slow to answer. Waiting a little longer…");
    });
    if (state === "ready") {
      release(form, submitter);
      return;
    }
    try {
      await outbox.add({
        userId: userId,
        path: path,
        label: formTitle(),
        summary: summaryOf(form),
        fields: fieldsOf(form, submitter),
      });
    } catch (error) {
      delete form.dataset.busy;
      showFormNotice(form, "error", "This device could not keep the entry, so it was not saved. Everything you typed is still here.");
      return;
    }
    formFunctions.reset.call(form);
    newKeys(form);
    fixDates();
    delete form.dataset.busy;
    showFormNotice(
      form,
      "success",
      state === "signed-out"
        ? "Saved on this device. Your sign-in has ended: sign in again and it will be sent."
        : "Saved on this device. There is no connection to the server, so it will be sent by itself when it is back."
    );
    askBrowserToSend();
    scheduleSend(FIRST_RETRY_MS);
  }

  async function signOut(form, submitter) {
    let unsent = 0;
    if (outbox && userId) {
      try {
        unsent = (await outbox.open(userId)).length;
      } catch (error) {
        unsent = 0;
      }
    }
    if (unsent) {
      const entries = unsent === 1 ? "1 entry made on this device has" : unsent + " entries made on this device have";
      const sure = window.confirm(
        entries +
          " not been accepted by the server yet. " +
          (unsent === 1 ? "It stays" : "They stay") +
          " on this device, and you will see " +
          (unsent === 1 ? "it" : "them") +
          " under “Waiting to send” when you sign in again. Sign out anyway?"
      );
      if (!sure) {
        return;
      }
    }
    forgetSaved(); // the service worker deletes the saved pages itself
    release(form, submitter);
  }

  document.addEventListener(
    "submit",
    function (event) {
      const form = event.target;
      if (
        !(form instanceof HTMLFormElement) ||
        (form.getAttribute("method") || "get").toLowerCase() !== "post" ||
        form.dataset.released
      ) {
        return;
      }
      const path = new URL(form.getAttribute("action") || "", window.location.href).pathname;
      if (path === logoutPath) {
        event.preventDefault();
        signOut(form, event.submitter);
        return;
      }
      if (form.dataset.offline === "queue" && outbox && userId) {
        event.preventDefault();
        keepOrSend(form, event.submitter, path);
        return;
      }
      if (navigator.onLine) {
        return;
      }
      // A change to a record, an approval and the like need the server: keep the page and what was typed.
      event.preventDefault();
      showFormNotice(
        form,
        "error",
        "You are offline, so this was not sent. It can only be done with the internet. Everything you typed is still here: press the button again when it is back."
      );
    },
    true
  );

  // ---- Sending what was kept ----------------------------------------------------------------
  let retryTimer = null;
  let retryDelay = FIRST_RETRY_MS;

  function scheduleSend(delay) {
    window.clearTimeout(retryTimer);
    retryTimer = window.setTimeout(trySend, delay);
  }

  // Ask the browser to send the entries even if this page is closed first (Chrome and Edge).
  function askBrowserToSend() {
    navigator.serviceWorker.ready
      .then(function (registration) {
        return registration.sync && registration.sync.register(SYNC_TAG);
      })
      .catch(function () {
        /* No Background Sync here: the timer and the online event do the job while a page is open. */
      });
  }

  async function trySend() {
    if (!outbox || !userId) {
      return;
    }
    window.clearTimeout(retryTimer);
    let waiting;
    try {
      waiting = (await outbox.open(userId)).filter(function (entry) {
        return entry.status === "waiting";
      });
    } catch (error) {
      return;
    }
    if (!waiting.length) {
      retryDelay = FIRST_RETRY_MS;
      return;
    }
    const result = navigator.onLine ? await outbox.sendAll() : { unreachable: true };
    if (!result.unreachable) {
      tellServerAnswered();
    }
    if (result.sent) {
      showStatus(result.sent === 1 ? "1 entry was sent." : result.sent + " entries were sent.", 6);
    }
    if (result.refused) {
      showStatus(
        (result.refused === 1 ? "1 entry was" : result.refused + " entries were") + " not accepted. Open “Waiting to send” to see why.",
        12
      );
    }
    if (result.unreachable || result.busy) {
      if (result.unreachable) {
        markBehind();
      }
      askBrowserToSend();
      scheduleSend(retryDelay);
      retryDelay = Math.min(retryDelay * 2, LAST_RETRY_MS); // do not keep asking a server that is down
    } else {
      retryDelay = FIRST_RETRY_MS;
    }
  }

  // The number next to "Waiting to send" in the menu; the menu line itself shows only while something waits.
  function showCount() {
    if (!outbox || !userId) {
      return;
    }
    outbox
      .open(userId)
      .then(function (entries) {
        const refused = entries.filter(function (entry) {
          return entry.status === "refused";
        }).length;
        document.querySelectorAll("[data-waiting-item]").forEach(function (item) {
          item.hidden = entries.length === 0;
        });
        document.querySelectorAll("[data-waiting-count]").forEach(function (badge) {
          badge.hidden = entries.length === 0;
          badge.textContent = String(entries.length);
          badge.dataset.attention = refused ? "1" : "";
          badge.title = refused ? refused + " need attention" : entries.length + " waiting to be sent";
        });
      })
      .catch(function () {
        /* Storage is not available: no number is shown. */
      });
  }

  // ---- Installing the app ---------------------------------------------------------------------
  // The browser says when the app can be installed; the profile menu (and the phone menu) then show an
  // "Install app" button. Safari on an iPhone has no such button to offer, so it gets a line saying where to look.
  let installOffer = null;

  function showInstall() {
    const iphone = /iphone|ipad|ipod/i.test(window.navigator.userAgent) && !window.navigator.standalone;
    document.querySelectorAll("[data-install]").forEach(function (box) {
      box.hidden = !(installOffer || iphone);
      box.querySelector("[data-install-now]").hidden = !installOffer;
      box.querySelector("[data-install-text]").textContent = installOffer
        ? "Put this app on this device."
        : "To put this app on your iPhone, tap Share, then Add to Home Screen.";
    });
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault(); // the button in the profile menu asks instead
    installOffer = event;
    showInstall();
  });
  window.addEventListener("appinstalled", function () {
    installOffer = null;
    showInstall();
  });
  document.querySelectorAll("[data-install-now]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (!installOffer) {
        return;
      }
      installOffer.prompt();
      installOffer.userChoice.then(function () {
        installOffer = null; // an offer can be used once
        showInstall();
      });
    });
  });

  // ---- Start ------------------------------------------------------------------------------
  if (window.location.pathname === loginPath) {
    forgetSaved(); // signed out or expired: the next sign-in saves the pages again
  }

  fixDates();
  if (document.body.dataset.offlineCopy) {
    newKeys(document);
    markBehind(); // this page came from the saved copies, so the server was out of reach
  }
  showSavedState();
  showInstall();
  if (outbox) {
    outbox.onChange(showCount);
    showCount();
  }

  navigator.serviceWorker
    .register(workerUrl, { scope: scope })
    .then(function () {
      return navigator.serviceWorker.ready;
    })
    .then(function (registration) {
      readyRegistration = registration;
      // Wait a moment so sending and saving never slow the page the user came for.
      window.setTimeout(function () {
        trySend().then(function () {
          return refreshAll(false);
        });
      }, 2500);
      window.addEventListener("online", function () {
        showConnectionState();
        showSavedState();
        trySend().then(function () {
          return refreshAll(false);
        });
      });
      document.addEventListener("visibilitychange", function () {
        if (document.visibilityState === "visible") {
          trySend().then(function () {
            return refreshAll(false);
          });
        }
      });
      // The browser's "online" event does not fire when only the server was down. While the device is behind,
      // ask now and then whether the server is back; a refresh that fails costs one small request.
      window.setInterval(async function () {
        if (!isBehind() || refreshing || !navigator.onLine || document.visibilityState !== "visible") {
          return;
        }
        // One small question first, so a server that is still down or slow costs one request a minute.
        if ((await serverState()) === "ready") {
          refreshAll(false);
        }
      }, RETURN_CHECK_MS);
      document.querySelectorAll("[data-refresh-now]").forEach(function (refreshButton) {
        refreshButton.addEventListener("click", async function () {
          if (refreshing) {
            return;
          }
          await trySend();
          if (!(await refreshAll(true))) {
            showStatus("The pages could not be refreshed just now. Try again in a moment.", 6);
          }
        });
      });
    })
    .catch(function () {
      /* No service worker (private window, blocked): the ERP works online as before. */
    });

  window.addEventListener("offline", function () {
    markBehind();
    showConnectionState();
    showSavedState();
  });
  window.addEventListener("storage", showSavedState); // another tab finished a refresh
  if (!navigator.onLine) {
    showConnectionState();
  }
})();
