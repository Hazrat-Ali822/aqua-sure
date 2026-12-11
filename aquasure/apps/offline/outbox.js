/* The queue of entries kept on this device (docs/offline-design.md, phase 2).
 *
 * Shared by the pages (loaded in app/base.html) and the service worker (importScripts), so it uses
 * only what both have: IndexedDB and fetch. It adds one global, AquaOutbox.
 *
 * An entry is a form as it was typed: where it posts to, its fields, and who made it and when.
 * Entries are sent oldest first, one at a time, each with its own number so that a repeated send
 * posts once. Only the person who made an entry can send it: the session is checked first.
 */
(function (root) {
  "use strict";

  const DB_NAME = "aquasure-outbox";
  const STORE = "entries";
  const SESSION_URL = "/app/offline/session/";
  // Entries that were sent stay in the list for a while, so people can see what went through.
  const KEEP_SENT_MS = 3 * 24 * 60 * 60 * 1000;
  const LOCK_NAME = "aquasure-outbox-send";

  // Windows, tabs and the service worker tell each other when the list changed.
  const listeners = [];
  const channel = "BroadcastChannel" in root ? new BroadcastChannel("aquasure-outbox") : null;
  if (channel) {
    channel.onmessage = changed;
  }

  function changed() {
    listeners.forEach(function (listener) {
      try {
        listener();
      } catch (error) {
        /* one broken listener must not stop the others */
      }
    });
  }

  function announce() {
    changed();
    if (channel) {
      channel.postMessage("changed");
    }
  }

  function openDatabase() {
    return new Promise(function (resolve, reject) {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = function () {
        request.result.createObjectStore(STORE, { keyPath: "id" });
      };
      request.onsuccess = function () {
        resolve(request.result);
      };
      request.onerror = function () {
        reject(request.error);
      };
    });
  }

  async function run(mode, action) {
    const db = await openDatabase();
    try {
      return await new Promise(function (resolve, reject) {
        const transaction = db.transaction(STORE, mode);
        const result = action(transaction.objectStore(STORE));
        transaction.oncomplete = function () {
          resolve(result && "result" in result ? result.result : undefined);
        };
        transaction.onerror = function () {
          reject(transaction.error);
        };
        transaction.onabort = function () {
          reject(transaction.error);
        };
      });
    } finally {
      db.close();
    }
  }

  function all() {
    return run("readonly", function (store) {
      return store.getAll();
    }).then(function (entries) {
      return (entries || []).sort(function (a, b) {
        return a.madeAt < b.madeAt ? -1 : a.madeAt > b.madeAt ? 1 : 0;
      });
    });
  }

  async function save(entry) {
    await run("readwrite", function (store) {
      store.put(entry);
    });
    announce();
  }

  async function remove(id) {
    await run("readwrite", function (store) {
      store.delete(id);
    });
    announce();
  }

  function newId() {
    return root.crypto.randomUUID();
  }

  // Put a form that could not be sent on the list. ``details`` is what the page knows about it.
  async function add(details) {
    const entry = {
      id: newId(),
      userId: String(details.userId),
      path: details.path,
      label: details.label,
      summary: details.summary || [],
      fields: details.fields,
      madeAt: new Date().toISOString(),
      status: "waiting",
      message: "",
      reasons: [],
      location: "",
    };
    await save(entry);
    return entry;
  }

  // The entries of one person that are not finished: waiting, or refused and not yet dealt with.
  async function open(userId) {
    return (await all()).filter(function (entry) {
      return entry.userId === String(userId) && entry.status !== "sent";
    });
  }

  async function sessionInfo() {
    const response = await fetch(SESSION_URL, { credentials: "same-origin", cache: "no-store" });
    if (!response.ok) {
      throw new Error("session");
    }
    return response.json();
  }

  async function post(entry, token) {
    const response = await fetch(entry.path, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded",
        Accept: "application/json",
        "X-CSRFToken": token,
        "X-Offline-Entry-Id": entry.id,
        "X-Offline-Made-At": entry.madeAt,
      },
      body: new URLSearchParams(entry.fields),
    });
    const type = response.headers.get("Content-Type") || "";
    if (!type.includes("application/json")) {
      return { status: "try_again" }; // a proxy or an error page, not our answer
    }
    return response.json();
  }

  // Send what can be sent. Resolves with what happened; never rejects for a missing connection.
  //   { sent, refused }          how many were accepted and refused in this run
  //   { unreachable: true }      the server could not be reached or asked to try again later
  //   { signedOut: true }        nobody is signed in, or the session ended
  //   { busy: true }             another window or the service worker is already sending
  // Only one sender runs at a time on a device. If two ever did, nothing would be posted twice: the
  // server answers the second send of an entry with the first answer.
  async function sendAll() {
    const locks = root.navigator && root.navigator.locks;
    if (!locks) {
      return sendWaiting();
    }
    const outcome = await locks.request(LOCK_NAME, { ifAvailable: true }, function (lock) {
      return lock ? sendWaiting() : { busy: true };
    });
    return outcome;
  }

  async function sendWaiting() {
    const result = { sent: 0, refused: 0 };
    let session;
    try {
      session = await sessionInfo();
    } catch (error) {
      return { unreachable: true, sent: 0, refused: 0 };
    }
    if (!session.user_id) {
      return { signedOut: true, sent: 0, refused: 0 };
    }
    const mine = String(session.user_id);
    const waiting = (await all()).filter(function (entry) {
      return entry.userId === mine && entry.status === "waiting";
    });
    for (const entry of waiting) {
      let answer;
      try {
        answer = await post(entry, session.csrf_token);
      } catch (error) {
        result.unreachable = true;
        break;
      }
      if (answer.status === "sent") {
        entry.status = "sent";
        entry.message = answer.message || "";
        entry.location = answer.location || "";
        entry.sentAt = new Date().toISOString();
        await save(entry);
        result.sent += 1;
      } else if (answer.status === "refused") {
        entry.status = "refused";
        entry.reasons = answer.reasons || [];
        await save(entry);
        result.refused += 1;
      } else if (answer.status === "sign_in_needed") {
        result.signedOut = true;
        break;
      } else {
        result.unreachable = true; // "try_again", or an answer we do not know
        break;
      }
    }
    await forgetOldSent();
    return result;
  }

  async function forgetOldSent() {
    const cutoff = Date.now() - KEEP_SENT_MS;
    for (const entry of await all()) {
      if (entry.status === "sent" && Date.parse(entry.sentAt || entry.madeAt) < cutoff) {
        await remove(entry.id);
      }
    }
  }

  // Put a refused entry back in the queue. The server keeps no record of an entry it refused, so
  // sending it again under the same number is safe, and it is accepted once the reason is gone.
  async function sendAgain(id) {
    const entry = (await all()).find(function (item) {
      return item.id === id;
    });
    if (!entry) {
      return;
    }
    entry.status = "waiting";
    entry.reasons = [];
    await save(entry);
  }

  root.AquaOutbox = {
    add: add,
    all: all,
    open: open,
    remove: remove,
    save: save,
    sendAll: sendAll,
    sendAgain: sendAgain,
    onChange: function (listener) {
      listeners.push(listener);
    },
  };
})(self);
