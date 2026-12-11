/* AQUA SURE service worker. Its scope is /app/ (the ERP); the public website is not touched.
 *
 * Pages    network first; when the server cannot be reached, the copy saved on this device.
 * Files    saved copy first, refreshed in the background (the /static/ styles, scripts and images).
 * Entries  kept on the device by the page (static/js/pwa.js) and sent by AquaOutbox, which this worker
 *          also runs when the browser says the connection is back (Background Sync) or a page asks.
 *          A form that reaches here unsent gets a clear message instead of a browser error page.
 *
 * Nothing is saved for the sign-in, sign-out and password pages. Signing out, or reaching the
 * sign-in page (the session ended), deletes every saved page from this device.
 */
"use strict";

importScripts("/app/outbox.js"); // the queue of entries kept on the device (defines AquaOutbox)

const VERSION = "v3"; // v3: edit pages carry a stamp of the record, so pages saved by v2 are saved again
const STATIC_CACHE = "aquasure-static-" + VERSION;
const PAGE_CACHE = "aquasure-pages-" + VERSION;

const APP_PATH = "/app/";
const SESSION_URL = "/app/offline/session/";
const OUTBOX_TAG = "aquasure-outbox";
const OUTBOX_URL = "/app/outbox.js"; // a script every ERP page loads, so it is kept like the /static/ files
const STATIC_PATH = "/static/";
const OFFLINE_URL = "/app/offline/";
const LOGIN_URL = "/app/login/";
const LOGOUT_URL = "/app/logout/";
const NEVER_SAVE = [LOGIN_URL, LOGOUT_URL, "/app/password/", "/app/password/done/", OFFLINE_URL];

const MAX_SAVED_PAGES = 300;
// With a saved copy at hand, a server that has not answered in this time counts as unreachable.
const SLOW_SERVER_MS = 6000;
// A page asked for in the background (to refresh the saved copy) is not waited for by anybody, so a slow server
// gets longer: giving up at 6 seconds would leave the same page unrefreshed every time.
const WARM_FETCH_MS = 30000;

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(STATIC_CACHE)
      .then((cache) => cache.add(new Request(OFFLINE_URL, { credentials: "same-origin" })))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith("aquasure-") && name !== STATIC_CACHE && name !== PAGE_CACHE) {
          await caches.delete(name);
        }
      }
      await self.clients.claim();
    })()
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  // Fonts and other outside files stay with the browser; the page's own security policy governs them.
  if (url.origin !== self.location.origin) {
    return;
  }
  // Entries being sent, and the question who is signed in, go straight to the server.
  if (url.pathname === SESSION_URL || request.headers.has("X-Offline-Entry-Id")) {
    return;
  }
  if (request.method === "POST") {
    if (url.pathname.startsWith(APP_PATH)) {
      event.respondWith(handlePost(request, url));
    }
    return;
  }
  if (request.method !== "GET") {
    return;
  }
  if (isOwnFile(url)) {
    event.respondWith(staticFile(event, request));
  } else if (url.pathname.startsWith(APP_PATH) && wantsPage(request)) {
    event.respondWith(page(request, url));
  }
});

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "precache") {
    event.waitUntil(precache(data.urls || []));
  } else if (data.type === "clear") {
    event.waitUntil(clearPages());
  } else if (data.type === "send-outbox") {
    event.waitUntil(sendKeptEntries().catch(() => {}));
  }
});

// The browser calls this when the connection is back, even if no page is open (Chrome and Edge).
self.addEventListener("sync", (event) => {
  if (event.tag === OUTBOX_TAG) {
    event.waitUntil(sendKeptEntries());
  }
});

async function sendKeptEntries() {
  const result = await AquaOutbox.sendAll(); // open pages hear about the changes through AquaOutbox
  if (result.unreachable) {
    throw new Error("The server could not be reached"); // makes the browser try again later
  }
}

function isOwnFile(url) {
  return url.pathname.startsWith(STATIC_PATH) || url.pathname === OUTBOX_URL;
}

// A page the browser is opening, or one the app asks for in advance (the "X-Offline-Warm" header).
function wantsPage(request) {
  return request.mode === "navigate" || request.headers.get("X-Offline-Warm") === "1";
}

async function page(request, url) {
  const cache = await caches.open(PAGE_CACHE);
  const saved = await cache.match(url.href);
  let response;
  try {
    const warm = request.headers.get("X-Offline-Warm") === "1";
    response = await fetchWithin(request, warm ? WARM_FETCH_MS : saved ? SLOW_SERVER_MS : 0);
  } catch (error) {
    return saved ? withBanner(saved) : offlineFallback();
  }
  const reachedLogin = new URL(response.url || request.url).pathname === LOGIN_URL;
  if (reachedLogin && (response.redirected || url.pathname === LOGIN_URL) && response.ok) {
    await clearPages(); // the session ended or the user is signing in: nothing saved stays behind
  } else if (canSave(response, url)) {
    await savePage(cache, url, response.clone());
  }
  return response;
}

function fetchWithin(request, milliseconds) {
  if (!milliseconds) {
    return fetch(request);
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), milliseconds);
  return fetch(request, { signal: controller.signal }).finally(() => clearTimeout(timer));
}

function canSave(response, url) {
  const type = response.headers.get("Content-Type") || "";
  return (
    response.status === 200 &&
    response.type === "basic" &&
    !response.redirected &&
    type.includes("text/html") &&
    !NEVER_SAVE.includes(url.pathname)
  );
}

async function savePage(cache, url, response) {
  const html = await response.text();
  // A page showing a message ("Saved", or a form with errors) is left out: the old copy stays.
  // A fixed note on a form (role="note") is part of the page and does not count.
  if (/class="alert alert-[a-z]+" role="(alert|status)"/.test(html)) {
    return;
  }
  await cache.put(
    url.href,
    new Response(html, {
      status: 200,
      headers: { "Content-Type": "text/html; charset=utf-8", "X-Saved-At": new Date().toISOString() },
    })
  );
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - MAX_SAVED_PAGES; i++) {
    await cache.delete(keys[i]);
  }
}

async function withBanner(saved) {
  const html = await saved.text();
  const savedAt = saved.headers.get("X-Saved-At");
  const when = savedAt
    ? new Date(savedAt).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
    : "earlier";
  const banner =
    '<div class="offline-banner" role="status">The server cannot be reached. This is the copy saved on this device (' +
    when +
    "). It may be out of date.</div>";
  // The save time is kept on the page so that dates pre-filled when it was saved can be put right.
  const marker = ' data-offline-copy="' + (savedAt || "") + '"';
  // X-From-Saved-Copy lets the page tell this answer from the server's: a refresh that is answered from the
  // saved copies has not refreshed anything.
  return new Response(html.replace(/<body([^>]*)>/i, "<body$1" + marker + ">" + banner), {
    status: 200,
    headers: { "Content-Type": "text/html; charset=utf-8", "X-From-Saved-Copy": "1" },
  });
}

async function offlineFallback() {
  const cache = await caches.open(STATIC_CACHE);
  const saved = await cache.match(OFFLINE_URL);
  return saved || new Response("No connection.", { status: 503, headers: { "Content-Type": "text/plain" } });
}

async function staticFile(event, request) {
  const cache = await caches.open(STATIC_CACHE);
  const saved = await cache.match(request);
  const refresh = fetch(request).then((response) => {
    if (response.ok && response.type === "basic") {
      cache.put(request, response.clone());
    }
    return response;
  });
  if (saved) {
    event.waitUntil(refresh.catch(() => {}));
    return saved;
  }
  return refresh;
}

async function precache(urls) {
  const cache = await caches.open(STATIC_CACHE);
  await Promise.allSettled(
    urls
      .map((href) => new URL(href, self.location.origin))
      .filter((url) => url.origin === self.location.origin && isOwnFile(url))
      .map((url) => cache.add(url.href))
  );
}

function clearPages() {
  return caches.delete(PAGE_CACHE);
}

async function handlePost(request, url) {
  if (url.pathname === LOGOUT_URL) {
    await clearPages(); // signing out removes what this device saved, even if the server is out of reach
    try {
      return await fetch(request);
    } catch (error) {
      return htmlPage(
        "Signed out on this device",
        "The pages saved on this device were deleted. There is no connection, so the server could not be told: " +
          "sign out again when the internet is back.",
        200
      );
    }
  }
  try {
    return await fetch(request);
  } catch (error) {
    return htmlPage(
      "Not sent",
      "There is no connection, so this entry was not sent. Go back with the Back button, keep the page open and " +
        "send it again when the internet is back.",
      503
    );
  }
}

function htmlPage(title, message, status) {
  const html =
    '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width, initial-scale=1"><title>' +
    title +
    "</title></head><body><main><h1>" +
    title +
    "</h1><p>" +
    message +
    "</p></main></body></html>";
  return new Response(html, { status: status, headers: { "Content-Type": "text/html; charset=utf-8" } });
}
