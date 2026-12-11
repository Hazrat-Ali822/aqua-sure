# Installable and offline app — design

Owner request (2026-12-11): the whole ERP should install as a desktop app and a phone app, keep
working with no internet, send what was entered by itself when the internet is back, and bring the
newest data to both.

## Approach: one installable web app (PWA)

The ERP stays one Django codebase. A browser installs it from `/app/`:

- Windows: Edge or Chrome, address bar "Install" button. It opens in its own window with its own icon.
- Android: Chrome, menu "Install app". iPhone: Safari, Share, "Add to Home Screen".
- Updates reach every device by themselves; there is no store and no installer to ship.
- Later, if wanted: a Windows `.exe` and a Play Store listing can wrap the same app.

Native apps (a Windows program plus Android and iOS apps with their own local database) were
offered and not chosen. They give more control, but mean several times the work, and every posting
rule would have to be written twice.

## What "offline" means here

The ERP draws every page on the server. So the device keeps **saved copies of pages**, and
(from phase 2) a **queue of entries** that were made without a connection. It does not hold a copy
of the database and does not run the accounting rules itself; the server always does the posting.

This is the honest limit of the approach:

- A page opens offline only if it was saved on this device. Lists and the menu pages are saved
  after sign-in; other pages are saved when opened.
- Searching, filtering and paging with new choices needs the server. So do reports with a new
  month or date range. Offline, the last saved copy shows, with the time it was saved.
- Figures are as of the last connection. The page says so.

## Phases

| Phase | What the user gets | State |
| --- | --- | --- |
| 1. Install and saved pages | Install on desktop and phone. Menu pages saved after sign-in; visited pages saved. Offline banner with the save time, "No connection" page for pages never saved, status line, a form sent without a connection is refused without losing what was typed. Sign-out deletes the saved pages. | Built |
| 2. Waiting to send | An entry made offline is kept on the device, shown in a "Waiting to send" list, and sent by itself when the internet is back (or by a "Send now" button). The server refuses a repeat of the same entry. A "Needs attention" list holds entries the server refused, with the server's reason, so the user can fix and resend or delete. | Planned |
| 3. Fresh data | Saved pages refresh in the background when online. "Last updated" time and a "Refresh now" button. Edits made offline to an existing record are refused if the record changed meanwhile. | Planned |
| 4. Lock and wipe | Idle lock with a PIN on the device, and wipe of saved data when the device has not connected for a set number of days. | Planned |
| 5. Wrappers | Windows `.exe` and Play Store package, if the owner wants them. | Optional |

## Phase 1: how it works

- `apps/offline/` serves `/app/manifest.webmanifest`, `/app/sw.js` (the service worker) and
  `/app/offline/` (the "No connection" page). All three are public: the browser fetches them without a
  session and none holds business data. The worker is served from `/app/`, so its scope is the ERP only; the
  public website is never touched.
- `static/js/pwa.js` registers the worker, saves the menu pages once after sign-in (and again after 6
  hours), shows the status line, and keeps a form that cannot be sent on screen.
- The worker (`apps/offline/serviceworker.js`): pages are network first, with the saved copy when the server
  cannot be reached (or does not answer in 6 seconds and a copy exists). Files under `/static/` are
  saved copy first, refreshed in the background. At most 300 pages are kept.
- A page showing a message ("Saved", or a form with errors) is not saved, so an old message never
  comes back. A fixed note on a form (`role="note"`) does not count.
- Nothing is saved for sign-in, sign-out and password pages. Signing out deletes every saved page,
  even if the server is out of reach. Reaching the sign-in page (the session ended) deletes them too, so a
  second person who signs in on the same device never sees the first person's pages.
- A saved form carries a form token (CSRF) from when it was saved. Phase 2 asks the server for a fresh
  token before it sends a queued entry.

## Phase 2: rules for entries made offline

The device only queues the form as typed (with a client-made id). The server runs the same form and
the same posting service as online, in the order the entries were made. These rules are my proposal; the
owner and the accountant must confirm them before phase 2 is built.

1. **Date.** An entry keeps the date it was made on the device. If that month has been closed when it
   arrives, the server refuses it and it goes to "Needs attention".
2. **Numbers.** Invoice, load and other document numbers are given by the server when the entry arrives.
   Until then the entry shows "Waiting to send", not a number.
3. **Checks happen on arrival.** Stock, credit limit, closed month and permissions are checked when the
   server receives the entry. A refused entry is never posted. It stays on the device with the reason.
4. **Repeats.** Each entry has an id made on the device. The server remembers the ids it has handled, so
   a send that is repeated (a dropped connection, a double tap) posts once.
5. **Things that depend on each other.** A record made offline cannot be picked in another offline
   entry until it has been sent. Customers, products and the like should be created while online.
6. **Existing records.** A change to an existing record is refused if the record was changed by someone
   else after this device saved it.
7. **Online-only actions (proposed).** Closing a month, running payroll, and managing users and roles
   stay online-only, even though their pages can be read offline. Closing a month while other devices
   hold unsent entries dated in it would refuse those entries.
8. **Who sees what.** An entry stays under the user who made it. The owner sees a count of entries
   waiting or refused.

## Risks

- **Business data is stored on the device**, in the browser's storage, unencrypted. A lost phone or laptop
  that is not locked shows saved pages. Mitigation: sign-out wipes; phase 4 adds an idle PIN and a wipe after
  too many days offline. Staff should use a screen lock on every device that installs the app.
- **Offline access outlives the session.** The server session lasts 10 hours, but offline pages open without
  asking the server. Pages are deleted when the user signs out or reaches the sign-in page.
- **Browser storage can be cleared.** iPhone Safari clears a site's data after 7 days of not using it, unless
  the app was added to the Home Screen (installed apps are exempt). Any browser may clear storage when the
  device is short of space.
- **Background sending is not the same everywhere.** Android and desktop Chrome/Edge can send queued entries
  while the app is closed; iPhone sends when the app is opened.
- **Fonts.** Google Fonts are not saved by the worker (the page's security policy keeps them with the
  browser). Offline, the browser may fall back to system fonts.
- **Offline use needs one online visit first** after installing and after each sign-in, to save the pages.

## Testing

- Server parts have Django tests (`apps/offline/tests/`): manifest, icons, worker paths match the real
  URLs, never-saved pages, install links on app pages and none on the public website.
- Behaviour is checked in a browser by stopping the server: saved page opens with the banner, unsaved page
  shows "No connection", a form sent without a server is refused, sign-out deletes the saved pages.
- Phase 2 will add tests for repeat sends, closed months, refused entries and the order of replay.
