// Device lock for the installed ERP (docs/offline-design.md, phase 4).
//
// After a few minutes without use the app asks for a PIN, so a phone or computer left open or lost does not
// show the saved pages. This is a screen lock, not encryption: it keeps a person from using the app, and it
// cannot stop someone who can read the browser's storage.
//
// This script is loaded in the page head, without "defer": it must decide before the page is painted whether the
// page may be shown (CSS hides everything while <html> has the class "is-locked"). Where the PIN, the lock and the
// idle time are kept: localStorage, so every open window locks and unlocks together.
(function () {
  "use strict";

  const script = document.currentScript;
  const data = (script && script.dataset) || {};
  const userId = data.userId || ""; // empty on the sign-in page and on pages with nobody signed in
  const idleMs = (Number(data.idleMinutes) || 0) * 60 * 1000;
  const pinRequired = data.pinRequired === "1";
  const loginPath = data.loginPath || "/app/login/";
  const logoutPath = data.logoutPath || "/app/logout/";

  const PIN_KEY = "aquasure.pin.v1"; // {salt, hash}: the PIN is never kept itself
  const LOCK_KEY = "aquasure.lock.v1"; // "locked", or "locked-out" after too many wrong PINs
  const ACTIVE_KEY = "aquasure.lastActive.v1"; // when the app was last used
  const FAILS_KEY = "aquasure.pinFails.v1"; // wrong PINs in a row
  const MAX_TRIES = 5;
  const ITERATIONS = 150000;
  const PIN_PATTERN = /^[0-9]{4,8}$/;
  const root = document.documentElement;
  // Without these the PIN cannot be kept safely, so it is not offered (and never forced): nobody is locked out.
  const canHash = Boolean(window.isSecureContext && window.crypto && window.crypto.subtle && window.TextEncoder);

  function read(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function write(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (error) {
      /* Storage is not available: the lock cannot be kept, so it does not lock. */
    }
  }

  function drop(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (error) {
      /* Nothing to remove. */
    }
  }

  function clearAll() {
    [PIN_KEY, LOCK_KEY, ACTIVE_KEY, FAILS_KEY].forEach(drop);
  }

  // Reaching the sign-in page means signed out or expired: the next person starts clean.
  if (window.location.pathname === loginPath) {
    clearAll();
    return;
  }
  if (!userId) {
    return;
  }

  function pinRecord() {
    try {
      const record = JSON.parse(read(PIN_KEY));
      return record && record.salt && record.hash ? record : null;
    } catch (error) {
      return null;
    }
  }

  function state() {
    const value = read(LOCK_KEY) || "";
    if (value === "locked" && !pinRecord()) {
      drop(LOCK_KEY); // a lock with no PIN to open it would trap the person
      return "";
    }
    return value;
  }

  function touch() {
    write(ACTIVE_KEY, String(Date.now()));
  }

  // Locks when the app was left alone for too long. Times are compared, not timers counted: a window in the
  // background has its timers slowed or stopped, and the app may have been closed for hours.
  function lockIfIdle() {
    if (!idleMs || state() || !pinRecord()) {
      return;
    }
    const last = Number(read(ACTIVE_KEY) || 0);
    if (last && Date.now() - last > idleMs) {
      write(LOCK_KEY, "locked");
    }
  }

  function mustSetPin() {
    return pinRequired && canHash && !pinRecord() && state() !== "locked-out";
  }

  // ---- Before the page is painted -----------------------------------------------------------
  lockIfIdle();
  if (state() || mustSetPin()) {
    root.classList.add("is-locked");
  } else {
    touch(); // opening a page counts as use
  }

  // ---- The PIN ------------------------------------------------------------------------------
  function toHex(bytes) {
    return Array.from(bytes, function (byte) {
      return (byte < 16 ? "0" : "") + byte.toString(16);
    }).join("");
  }

  function fromHex(text) {
    const bytes = new Uint8Array(text.length / 2);
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = parseInt(text.substr(i * 2, 2), 16);
    }
    return bytes;
  }

  async function digest(pin, salt) {
    const key = await window.crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
    const bits = await window.crypto.subtle.deriveBits(
      { name: "PBKDF2", salt: salt, iterations: ITERATIONS, hash: "SHA-256" },
      key,
      256
    );
    return toHex(new Uint8Array(bits));
  }

  async function savePin(pin) {
    const salt = window.crypto.getRandomValues(new Uint8Array(16));
    write(PIN_KEY, JSON.stringify({ salt: toHex(salt), hash: await digest(pin, salt) }));
    drop(FAILS_KEY);
  }

  async function pinIsRight(pin) {
    const record = pinRecord();
    return Boolean(record && pin) && (await digest(pin, fromHex(record.salt))) === record.hash;
  }

  // ---- What is on the screen ----------------------------------------------------------------
  let panel = null;
  let panelKind = ""; // "unlock", "locked-out", "set-first" (a PIN is a must), or "set" / "change" from the menu
  let inertNodes = [];
  let focusBefore = null;

  function el(tag, attributes, children) {
    const node = document.createElement(tag);
    Object.keys(attributes || {}).forEach(function (name) {
      if (name === "text") {
        node.textContent = attributes[name];
      } else {
        node.setAttribute(name, attributes[name]);
      }
    });
    (children || []).forEach(function (child) {
      node.appendChild(child);
    });
    return node;
  }

  function pinField(label, name) {
    const input = el("input", {
      type: "password",
      name: name,
      inputmode: "numeric",
      pattern: "[0-9]*",
      maxlength: "8",
      autocomplete: "off",
      required: "required",
    });
    return { wrap: el("label", { class: "lock-field" }, [el("span", { text: label }), input]), input: input };
  }

  function removePanel() {
    if (!panel) {
      return;
    }
    panel.remove();
    panel = null;
    panelKind = "";
    inertNodes.forEach(function (node) {
      node.inert = false;
      node.removeAttribute("aria-hidden");
    });
    inertNodes = [];
    root.classList.remove("is-locked");
    if (focusBefore && focusBefore.isConnected) {
      focusBefore.focus();
    }
    focusBefore = null;
  }

  function showPanel(kind, content, focusInput) {
    if (!panel) {
      focusBefore = document.activeElement;
      panel = el("div", { class: "lock-screen", role: "dialog", "aria-modal": "true", "aria-labelledby": "lock-title" });
      document.body.appendChild(panel);
      Array.from(document.body.children).forEach(function (node) {
        if (node !== panel && !node.inert) {
          node.inert = true; // no keyboard or screen reader can reach what is behind the panel
          node.setAttribute("aria-hidden", "true");
          inertNodes.push(node);
        }
      });
    }
    panelKind = kind;
    if (kind === "unlock" || kind === "locked-out" || kind === "set-first") {
      root.classList.add("is-locked"); // the style sheet hides the page too, whatever the panel does
    }
    panel.replaceChildren(el("div", { class: "lock-card" }, content));
    if (focusInput) {
      focusInput.focus();
    }
  }

  function message() {
    return el("p", { class: "lock-error", role: "alert", hidden: "hidden" });
  }

  function say(node, text) {
    node.textContent = text;
    node.hidden = !text;
  }

  // A form's own sign-out button is used when the page has one, so the usual checks run (unsent entries are
  // asked about, the saved pages are deleted). The sign-in page then clears the lock.
  function signOut() {
    let form = document.querySelector("form[action='" + logoutPath + "']");
    if (!form) {
      form = el("form", { method: "post", action: logoutPath, hidden: "hidden" });
      const cookie = document.cookie.match(/(?:^|; )csrftoken=([^;]*)/);
      form.appendChild(el("input", { type: "hidden", name: "csrfmiddlewaretoken", value: cookie ? decodeURIComponent(cookie[1]) : "" }));
      document.body.appendChild(form);
    }
    HTMLFormElement.prototype.requestSubmit.call(form);
  }

  function lockedOutPanel() {
    showPanel("locked-out", [
      el("h1", { id: "lock-title", text: "Locked" }),
      el("p", { text: "Too many wrong PINs. The pages saved on this device were deleted." }),
      el("p", { text: "Sign out, then sign in again with your password." }),
      el("button", { type: "button", class: "btn btn-primary", text: "Sign out" }),
    ]);
    panel.querySelector("button").addEventListener("click", signOut);
  }

  function lockOut() {
    write(LOCK_KEY, "locked-out");
    drop(PIN_KEY);
    drop(FAILS_KEY);
    window.dispatchEvent(new Event("aquasure:wipe")); // pwa.js deletes the saved pages
    lockedOutPanel();
  }

  function unlockPanel() {
    const pin = pinField("PIN", "pin");
    const error = message();
    const form = el("form", { class: "lock-form", novalidate: "novalidate" }, [
      pin.wrap,
      error,
      el("button", { type: "submit", class: "btn btn-primary", text: "Unlock" }),
    ]);
    const forgot = el("button", { type: "button", class: "lock-link", text: "Forgot your PIN? Sign out" });
    showPanel(
      "unlock",
      [
        el("h1", { id: "lock-title", text: "Locked" }),
        el("p", { text: "Enter your PIN to carry on. What you were doing is still here." }),
        form,
        forgot,
      ],
      pin.input
    );
    forgot.addEventListener("click", signOut);
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (await pinIsRight(pin.input.value)) {
        drop(FAILS_KEY);
        drop(LOCK_KEY);
        touch();
        removePanel(); // in place: nothing is reloaded, so what was typed on the page stays
        renderMenu();
        return;
      }
      const fails = Number(read(FAILS_KEY) || 0) + 1;
      write(FAILS_KEY, String(fails));
      if (fails >= MAX_TRIES) {
        lockOut();
        return;
      }
      pin.input.value = "";
      pin.input.focus();
      const left = MAX_TRIES - fails;
      say(error, "That PIN is not right. " + left + (left === 1 ? " try is" : " tries are") + " left.");
    });
  }

  // Setting, changing or turning off the PIN. ``first`` is the case where a PIN is a must and there is none yet.
  function setPanel(first) {
    const hasPin = Boolean(pinRecord());
    const current = hasPin ? pinField("Current PIN", "current") : null;
    const fresh = pinField(hasPin ? "New PIN" : "PIN", "new");
    const again = pinField("Type it again", "again");
    const error = message();
    const buttons = [el("button", { type: "submit", class: "btn btn-primary", text: "Save PIN" })];
    const cancel = el("button", { type: "button", class: "btn btn-outline", text: "Cancel" });
    const turnOff = el("button", { type: "button", class: "lock-link", text: "Turn the lock off" });
    if (!first) {
      buttons.push(cancel);
    }
    const form = el(
      "form",
      { class: "lock-form", novalidate: "novalidate" },
      (current ? [current.wrap] : []).concat([fresh.wrap, again.wrap, error, el("div", { class: "lock-buttons" }, buttons)])
    );
    showPanel(
      first ? "set-first" : hasPin ? "change" : "set",
      [
        el("h1", { id: "lock-title", text: hasPin ? "Change PIN" : "Set a PIN" }),
        el("p", {
          text: first
            ? "Choose a PIN of 4 to 8 digits. The app asks for it after a few minutes without use."
            : "A PIN of 4 to 8 digits. The app asks for it after a few minutes without use.",
        }),
        form,
      ].concat(hasPin && !pinRequired ? [turnOff] : []),
      current ? current.input : fresh.input
    );
    cancel.addEventListener("click", removePanel);
    turnOff.addEventListener("click", async function () {
      if (!current.input.value || !(await pinIsRight(current.input.value))) {
        say(error, "Type your current PIN above to turn the lock off.");
        current.input.focus();
        return;
      }
      drop(PIN_KEY);
      drop(LOCK_KEY);
      drop(FAILS_KEY);
      removePanel();
      renderMenu();
    });
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (current && !(await pinIsRight(current.input.value))) {
        say(error, "The current PIN is not right.");
        current.input.focus();
        return;
      }
      if (!PIN_PATTERN.test(fresh.input.value)) {
        say(error, "The PIN must be 4 to 8 digits.");
        fresh.input.focus();
        return;
      }
      if (fresh.input.value !== again.input.value) {
        say(error, "The two PINs are not the same.");
        again.input.focus();
        return;
      }
      await savePin(fresh.input.value);
      touch();
      removePanel();
      renderMenu();
    });
  }

  // Shows the panel the saved state calls for, or takes it away.
  function apply() {
    const locked = state();
    if (locked === "locked-out") {
      if (panelKind !== "locked-out") {
        lockedOutPanel();
      }
    } else if (locked === "locked") {
      if (panelKind !== "unlock") {
        unlockPanel();
      }
    } else if (mustSetPin()) {
      if (panelKind !== "set-first") {
        setPanel(true);
      }
    } else if (panelKind === "unlock" || panelKind === "locked-out" || panelKind === "set-first") {
      removePanel(); // unlocked in another window
    }
  }

  function check() {
    lockIfIdle();
    apply();
  }

  // ---- The line in the profile menu ----------------------------------------------------------
  // The profile menu at the top right and the account group in the phone menu each hold a copy.
  function renderMenu() {
    const hasPin = Boolean(pinRecord());
    const minutes = idleMs / 60000;
    document.querySelectorAll("[data-device-lock]").forEach(function (box) {
      if (!canHash) {
        box.hidden = true;
        return;
      }
      box.hidden = false;
      box.querySelector("[data-device-lock-text]").textContent = hasPin
        ? idleMs
          ? "Locks after " + minutes + (minutes === 1 ? " minute" : " minutes") + " without use."
          : "A PIN is set."
        : "No PIN is set on this device.";
      box.querySelector("[data-device-lock-set]").textContent = hasPin ? "Change PIN" : "Set a PIN";
      box.querySelector("[data-device-lock-now]").hidden = !hasPin;
    });
  }

  function wireMenu() {
    document.querySelectorAll("[data-device-lock]").forEach(function (box) {
      box.querySelector("[data-device-lock-set]").addEventListener("click", function () {
        setPanel(false);
      });
      box.querySelector("[data-device-lock-now]").addEventListener("click", function () {
        write(LOCK_KEY, "locked");
        apply();
      });
    });
  }

  // ---- Start --------------------------------------------------------------------------------
  let lastWrite = 0;
  function used() {
    const now = Date.now();
    if (!panel && !state() && now - lastWrite > 5000) {
      lastWrite = now;
      touch();
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    wireMenu();
    renderMenu();
    apply();
    ["pointerdown", "keydown", "touchstart", "wheel", "mousemove"].forEach(function (name) {
      document.addEventListener(name, used, { capture: true, passive: true });
    });
    document.addEventListener("scroll", used, { capture: true, passive: true });
    window.setInterval(check, 10 * 1000);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") {
        check();
      }
    });
    // A page restored from the back/forward cache runs no script again, so it is checked here.
    window.addEventListener("pageshow", check);
    window.addEventListener("storage", function (event) {
      if (event.key === null || event.key === LOCK_KEY || event.key === PIN_KEY) {
        apply();
        renderMenu();
      }
    });
  });
})();
