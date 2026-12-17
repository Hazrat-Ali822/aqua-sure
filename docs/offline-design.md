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
| 2. Waiting to send | An entry made offline is kept on the device, shown in a "Waiting to send" list, and sent by itself when the internet is back (or by a "Send now" button). The server refuses a repeat of the same entry. A "Needs attention" list holds entries the server refused, with the server's reason, so the user can resend or delete. | Built for new entries only (see below) |
| 3a. Deliveries on the road | A salesman records spot and pre-booked deliveries with no connection. They are sent by themselves and the server checks each one against the load and the stock when it arrives. The pages of the loads a salesman is out with are saved ahead of time (see below). | Built |
| 3b. Fresh data and edits | Saved pages refresh in the background, and at once when the connection comes back. "Last updated" time and a "Refresh now" button in the profile menu (the name at the top right; at the foot of the phone menu). Edits to an existing record can be made offline; the server refuses one if the record changed meanwhile. Actions on a record (approve, cancel, pay, receive stock) stay online-only until the owner and the accountant decide. | Built for edits and refresh |
| 4. Lock and wipe | Idle lock with a PIN on the device, and wipe of saved pages when the device has not reached the server for a set number of days (7 by default). Unsent entries are kept. | Built |
| 5. Wrappers | Windows `.exe` and Play Store package, if the owner wants them. | Optional |

## Phase 1: how it works

- `apps/offline/` serves `/app/manifest.webmanifest`, `/app/sw.js` (the service worker) and
  `/app/offline/` (the "No connection" page). All three are public: the browser fetches them without a
  session and none holds business data. The worker is served from `/app/`, so its scope is the ERP only; the
  public website is never touched.
- `static/js/pwa.js` registers the worker, saves the menu pages once after sign-in (and again after 6
  hours), shows the status line, and keeps a form that cannot be sent on screen. The left menu shows
  only sections, so the pages to save come from `data-menu-pages` on the menu: one list of every
  page this user may open, built from `apps/core/menu.py`, the same list that feeds the menu and the
  top-bar tabs. The worker version and the saved-pages key moved to v5 when the menu changed, so
  copies of the old menu pages are saved again.
- The "Waiting to send" line of the left menu is hidden until this device holds an entry (or the page is open);
  `pwa.js` shows it from the same count that fills the number beside it. The profile menu also carries an
  "Install app" button, shown only when the browser offers installing (`beforeinstallprompt`), and on an iPhone
  a line saying to use Share, then Add to Home Screen.
- The worker (`apps/offline/serviceworker.js`): pages are network first, with the saved copy when the server
  cannot be reached (or does not answer in 20 seconds and a copy exists). Files under `/static/` are
  saved copy first, refreshed in the background. At most 300 pages are kept.
- A page showing a message ("Saved", or a form with errors) is not saved, so an old message never
  comes back. A fixed note on a form (`role="note"`) does not count.
- Nothing is saved for sign-in, sign-out and password pages. Signing out deletes every saved page,
  even if the server is out of reach. Reaching the sign-in page (the session ended) deletes them too, so a
  second person who signs in on the same device never sees the first person's pages.
- A saved form carries a form token (CSRF) from when it was saved. Phase 2 asks the server for a fresh
  token before it sends a queued entry.

## Phase 2: how it works

What can be kept on the device:

- **New entries only** (phase 2). A form is kept when it adds a record and its address holds no record id
  (`apps/offline/rules.py`: `entry_mode`). Examples: record an expense, a new sale, a new customer, a
  stock adjustment. Phase 3a added the two delivery forms and phase 3b added the edit forms (the stale-record
  check, rule 6). Actions on a record (approve, cancel, reverse, pay, receive stock, mark bottles made, accept,
  check in or settle a load) are still online-only: offline, nothing is sent and what was typed stays on the page.
- Month close and reopen, and every payroll step, are refused by the server even if a device sends
  them (`ONLINE_ONLY_URL_NAMES`).
- Templates mark each form with `data-offline="queue"` or `"online-only"` (`{% offline_mode %}`).

On the device (`apps/offline/outbox.js`, `static/js/pwa.js`, `static/js/waiting.js`):

- The queue is IndexedDB, shared by the pages and the service worker. An entry holds the form's fields
  (without its form token), who made it, when, and a short summary for the list. Only the person who made an
  entry can send it: the signed-in user is asked of the server first, and other people's entries are left.
- On submit of a "queue" form, the page asks the server who is signed in. With no connection at all the question
  fails at once. A slow server is waited for: after 5 seconds the form says "The server is slow to answer", and
  the question is given up after 20 seconds (`SLOW_MS`, `PROBE_MS` in `pwa.js`; a busy server on the free
  PythonAnywhere plan can take more than 5 seconds, and was once mistaken for no connection). If the server
  answers and it is the same person, the form is sent the ordinary way. Otherwise (no server, no internet,
  or the sign-in ended) the entry is kept, the form is cleared, and a message says it was saved on the device.
- Sending: oldest first, one at a time, each with its own entry id in a header. A fresh form token is taken
  from the session answer before each batch. Triggers: page load, the browser's `online` event, the page
  becoming visible, a timer with back-off (15 s up to 5 min) while a send fails, and Background Sync where the
  browser has it (the worker then sends with no page open). One sender at a time (Web Locks).
- An entry the server refuses becomes "Needs attention" with the reasons. It does not hold back the entries
  after it. "Try again" puts it back in the queue; "Remove" deletes it.
- Sent entries stay in the list for 3 days.
- Dates: a form page saved yesterday has yesterday pre-filled. On a saved copy, a date field still holding the
  day the copy was saved is moved to today on the device.
- Sign-out with entries still on the device asks first. Neither sign-out nor reaching the sign-in page
  deletes the queue (only the saved pages). A second person on the same device never sees or sends it.
- The pages where something new is entered are saved ahead of time too (`form_pages()`, asked with
  `?forms=1`), because they are one click from the menu.

On the server (`apps/offline/middleware.py`, model `OfflineEntry`):

- Only requests with the `X-Offline-Entry-Id` header are touched. The view runs unchanged (same form, same
  posting service) inside one transaction together with the row that records the entry id (unique per user).
  A repeat of an accepted entry returns the first answer and posts nothing. A refused entry is rolled back
  completely and leaves no row, so it can be sent again later.
- The views answer in different ways, so the answer is sorted from the status code and the queued messages:
  `sent` (with the message and the page to open), `refused` (with the reasons, taken from the form's field
  errors and alerts), `sign_in_needed`, or `try_again` (form token not accepted, server error). The messages
  the view queued are taken, so "Expense added." does not appear on the next page.
- A refused document action also comes back as a redirect (with an error message), so the message level
  decides, not the status code.

Open for the owner and the accountant: the rules below, and whether actions (approve, cancel, pay, receive
stock) should also be queued now that the stale-record check exists for edits (phase 3b). Not signed off yet;
the proposals below were built as written.

## Phase 3a: deliveries on the road

What is kept on the device (`FIELD_ACTION_URL_NAMES` in `apps/offline/rules.py`): the spot-delivery form
(`route_sales:drop_create`) and the form for a pre-booked order (`route_sales:drop_post`). Both belong to a
load, so they have a record id in the address; they are the only such forms that are kept.

What stays online-only, and why. The server refuses these even if a device sends them.

- **Accepting the load.** It is no longer a step the salesman must take: their first delivery accepts the
  load (2026-12-17). The pages of an issued load are therefore saved to the salesman's phone as well as those of
  a load on route, and a first delivery made without a connection accepts the load when it arrives, dated with
  the phone's time. The "Accept load" button itself still needs a connection.
- **Check-in and settling cash.** Both work from the deliveries the server already holds. Settling before a
  salesman's waiting deliveries arrive would book a cash shortage against the salesman that is not real.
- **Cancels and issuing stock.** Actions on a record: see phase 3b. Edits can be kept (phase 3b).

What the server checks when a delivery arrives. Nothing new is needed for the stale-record problem here:
`post_drop` locks the load and refuses unless the load is still on route, the planned drop is still planned, the
goods are still on the vehicle, the customer is active and the month is open. A refused delivery leaves nothing
behind and goes to "Needs attention" with the reason.

Three things that a saved page gets wrong, and what was done about each:

- **The one-time key.** A form that must not be saved twice by a double tap carries a hidden key (sales,
  payments, stock adjustments, deliveries and others). A saved copy of the page holds the same key every time it
  is opened, so two entries made from one copy would carry one key and the second would be taken for a repeat of
  the first and dropped, with the answer "sent". The server now replaces the key of an entry with the entry's own
  number (`ENTRY_KEY_FIELDS` in `apps/offline/middleware.py`). A test lists every such field in the project, so a
  new one cannot be added without being named there. This also corrects step 2 for all those forms.
  That covers entries kept on the device. A form sent the ordinary way from a saved copy has the same problem:
  the copy was saved from a page that may already have been sent (the worker saves every page it fetches), and
  when the page is opened from the copy and the connection is back by the time the form is sent, the used key
  would make the new delivery look like a repeat. So `pwa.js` gives a saved copy new keys when it opens and
  after a kept form is cleared (`KEY_FIELDS`, a test keeps it equal to `ENTRY_KEY_FIELDS`).
- **A quantity with no field.** The list of products is rebuilt from what is on the vehicle (or still open on the
  order). A saved copy can list a product that an earlier delivery has emptied. Django ignores a value with no
  field, so the delivery would have been saved without it. A non-zero quantity with no field is now an error
  (online as well).
- **The time.** The delivery form has no date, so a delivery sent the next day would be dated the next day, and
  one made on the last day of a month would land in the next month. The middleware puts the phone's time on the
  request (`request.offline_made_at`). It is accepted between 14 days ago and now, and the delivery is dated that
  time, but never before the load was accepted (or, for the delivery that accepts it, issued). A missing, older or invalid time means the time of arrival, as for
  an entry made online. The sale and the payment take their date from it; a month that has been closed by the time
  the entry arrives refuses it (rule 1).

Saving the pages ahead of time (`apps/route_sales/offline.py`, asked with `?field=1`): for the loads that are on
route and where the signed-in person is the salesman or the driver (the five newest at most) the phone saves the
load's page, its spot-delivery form and the form of each pre-booked order. It asks on every page load while
online and saves again when the list changed or after 10 minutes. A person who may not record deliveries gets
nothing. Signing out deletes them with the other saved pages.

Limits to know about:

- **Check-in before the deliveries are sent.** If the storekeeper checks a load in while the salesman's
  deliveries are still on the phone, those deliveries are refused for good (the load is no longer on route) and the
  check-in counts are missing them. The check-in page says to wait until "Waiting to send" is empty first. There is
  nothing in the system that stops this; it needs the office to ask the salesman.
- **The saved form is a snapshot.** It shows the quantities on the vehicle as they were when it was saved, and
  does not change after a delivery is queued. The server checks every entry, so the worst result of a stale
  number is an entry in "Needs attention".
- **The same pre-booked order tapped twice** gives one delivery and one entry in "Needs attention".
- **Prices** come from the price list when the delivery arrives, not when it was made.
- **A customer added meanwhile** cannot be picked, because the list is as saved (rule 5).
- **The load page does not change offline.** After the first delivery is queued, the saved page still shows the
  load as before; "Waiting to send" is where to look.
- The stock has to be issued to the load, and the app opened online once, so its pages get saved. A phone that was off while the office planned
  another order does not have that order's form until it is online again.

## Phase 3b: edits and fresh data

**Edits.** Every form that edits an existing record (`RecordUpdateView` in `apps/core/crud.py`, 25 of them) can
now be kept on the device and sent later, because the server checks that nobody changed the record in between.

- The edit page carries a stamp of the record: its time of last save (`offline_basis`, a hidden field). Every
  record has one (`updated_at`), and every service that changes a record saves it with that field.
- An edit sent from the device is accepted only if its stamp is the record's stamp now. A different or missing
  stamp is refused, nothing is changed, and "Needs attention" shows: "“Green Valley School (C-001)” was changed
  after this page was saved. Open it again, look at the changes, and enter yours again." The change may be
  somebody else's or an earlier entry made from the same saved page. A page saved before the stamp existed has
  none, so it is refused the same way.
- The record is locked for the check (`select_for_update`, only inside a kept entry, which is a transaction),
  so two kept edits made from one saved page cannot both pass. The second is refused. The lock only does
  something on PostgreSQL; on SQLite (the PythonAnywhere test site) the database allows one writer at a time
  anyway, and the tests only check that the lock is asked for.
- An edit sent the ordinary way (online) is not checked, as before.
- Rows saved with the record (a customer's addresses, an order's lines) count. The form always saves the record
  itself, so a change to the rows changes the stamp too (a test covers an edit with address rows).
- An edit is kept only if its page was opened online first. The edit pages are not saved ahead of time: there
  is one for every record, so the list would be as long as the data.
- The saved copies carry the stamp of the time they were saved; the worker's version went to v3 so older copies
  are saved again.

Still online-only, whatever the page says (the server refuses them):

- **Actions on a record**: approve, cancel, reverse, pay, receive stock, mark bottles made, accept, check in,
  settle, issue stock (every `DocumentActionView` and the load actions). Their result depends on more than one
  record, and a stale page can send the wrong amount. They need a decision from the owner and the accountant. To
  allow one later, set `offline_basis_check` on its view and give its form a stamp; no other change is needed.
- **Five edits are online-only too (proposed)**: the chart of accounts (`accounting:account_update`), the
  salary setup (`payroll:component_update`, `payroll:structure_update`) and the commission setup
  (`commission:plan_update`, `commission:assignment_update`). Changing an account or the way pay is worked out
  for a device that was offline for a day can change what other entries mean. There is no screen in the app to
  edit users or roles (they are managed outside `/app/`), so rule 7 is not affected. The other 20 edit forms are
  kept.

**Fresh data** (`static/js/pwa.js`). The menu pages were saved once every 6 hours at most, and a phone that came
back online waited out that time. Now:

- The saved pages are refreshed when the page opens and an hour has passed, and at once when the device was
  "behind". The device is marked behind when the browser says it is offline, when the server could not be reached
  for a refresh, a check or a send, or when a page was shown from the saved copies (the worker adds
  `X-From-Saved-Copy` to such an answer). A refresh whose pages came from the saved copies, or from the server's
  front door saying 502, 503 or 504, is not counted as done and stops there.
- A page the server answers with another error (404, 500) keeps its old copy and the refresh goes on, so one bad
  page cannot keep the others from being refreshed. The refresh then counts as done and says how many pages could
  not be refreshed. The worker waits up to 30 seconds for a page asked for in the background (20 seconds for a page
  somebody is waiting for), so a slow server is not mistaken for a server that is away. It was 6 seconds at first;
  the test site, on a small free server, often needs longer, most of all just after a restart, and showed the
  "server cannot be reached" notice on a server that was up.
- While behind, a page that is open asks every minute whether the server is back (the browser's `online` event
  does not fire when only the server was down). It asks the small "who is signed in" question first, and only
  starts a refresh when that is answered, so a server that is still down costs one tiny request a minute.
- A refresh runs under a browser lock, so several open tabs do not repeat it.
- Saving is quiet: no progress message is put on the page (only a first save on a device, "Ready to work offline.",
  a save that missed pages, and a salesman's "Your load and delivery pages are saved" are said out loud). The profile menu (the name at the top right, and the account group
  at the foot of the phone menu) shows "Saved pages updated 11 Dec, 15:44" (or "Showing the pages saved …" while behind) and a
  "Refresh now" button. The time is the end of the last refresh that finished; nothing is shown before the first.
  "Refresh now" also refreshes the pages of the loads, and tells the user when the server could not be reached.

Limits to know about:

- **Edits to something that was deleted or moved meanwhile** are refused by the usual rules (a missing record, no
  permission, a record that can no longer be edited).
- **A person who edits a record offline is not told what changed.** The reason says that it changed, not what.
- **The stamp is a time**, so two saves in the same clock tick would carry the same stamp. That needs two people
  to save one record at the same instant, which is not a case to plan for; the tests put the first save an hour
  back for this reason (on Windows the clock ticks every few milliseconds, which made them fail at random).
- **No test runs the page script.** The refresh rules were checked in a browser (below) and a test only checks
  that the worker and the script agree on the header and that the script has the pieces.

## Phase 4: lock and wipe

Two protections for a device that is lost, left open or not used for a long time. Both are about the copy of the
data kept on the device; neither changes what the server allows.

**Idle lock with a PIN** (`static/js/lock.js`, a script in the page's head that runs before the page is drawn).

- Any person can set a PIN (4 to 8 digits) from the profile menu: "Set a PIN". The app then locks itself after 5 minutes
  without use (a tap, a key press, a mouse move or a scroll counts as use) and when the person taps "Lock now". A locked app
  shows only a "Locked" panel; the page behind it is hidden, cannot be reached with the keyboard or a screen
  reader, and is left as it was, so a half-typed form is still there after unlocking. A page that is opened
  while locked, or opened again after the idle time, shows the panel and nothing else.
- The PIN is stored on the device as a salted hash (PBKDF2, SHA-256, 150,000 rounds, a random 16-byte salt), never
  as the digits. It never goes to the server. If the browser has no way to hash (an old browser, or a page that
  is not served over HTTPS), no PIN is offered.
- The time of last use, the lock and the wrong tries are kept in the browser's local storage, so every open
  window of the app locks and unlocks together.
- **Five wrong PINs in a row** delete the PIN and the saved pages on the device and leave only "Sign out" on the
  panel. The person signs out and signs in again with the password, which is the only way back. Entries not yet
  sent are kept (see below).
- "Forgot your PIN? Sign out" does the same sign-out as the menu button, so the offline sign-out rules apply
  (the saved pages are deleted; unsent entries are asked about first).
- The PIN, and the lock state, are cleared when the sign-in page is reached. So after a sign-out and a sign-in the
  person sets a PIN again.
- Optional settings (environment variables, all with a default, 0 turns the idle lock off):
  `OFFLINE_IDLE_LOCK_MINUTES` (default 5), `OFFLINE_PIN_REQUIRED` (default off: with it on, nobody can use the app
  on a device until a PIN is set, and the PIN cannot be turned off).

**Wipe after days without reaching the server** (`apps/offline/serviceworker.js`).

- The worker notes the time it last got a real answer from the server (a page answer below 500, a refreshed
  file, the "who is signed in" question, a send that was answered). If a saved page is asked for and that time is
  more than `OFFLINE_WIPE_AFTER_DAYS` days ago (default 7, 0 turns it off), the saved pages are deleted and a
  "Saved pages deleted" notice is shown instead (with the status 503, so a refresh does not take it for a fresh
  page). The next time the device reaches the server and the person signs in, the pages are saved again.
- The time is kept apart from the saved pages, so the wipe does not delete it. A missing time, or a time in the
  future (the clock was moved), counts from now and wipes nothing.
- **Entries not yet sent are not deleted** by either protection. They are the only copy of that work, and they
  are sent once the person signs in again. (Owner decision to confirm.)

Limits to know about:

- **A screen lock, not encryption.** Someone who can read the browser's storage (a person with the device and
  the browser's developer tools, or a program on it) can read the saved pages without the PIN, and can try short
  PINs against the stored hash without the five-try limit. The PIN keeps out a person who only picks up the
  device and uses the app. A strong device lock and a device passcode are still needed. Staff must have both.
- **The wipe only happens when the app or its worker runs.** A device that is never opened keeps its data until
  it is. Moving the device's clock back delays the wipe.
- **The phone's app switcher** may show a picture of the last page that was open before the app locked.
- **Signing out without a connection** deletes the saved pages and the PIN on that device, but the person's
  session on the server stays valid until it ends (10 hours after sign-in) or the person signs out online.
- **The PIN lasts until the next sign-in page.** It is not kept between sign-ins on purpose, so a PIN left behind
  by one person is never asked of the next.

Owner decisions to confirm: PIN required or optional; 5 minutes of idle time; 7 days; 5 wrong tries; unsent
entries kept on a wipe; the PIN lasting only until the next sign-in.

## Phase 2: rules for entries made offline

The device only queues the form as typed (with a client-made id). The server runs the same form and
the same posting service as online, in the order the entries were made. These rules are my proposal; the
owner and the accountant have not confirmed them yet. Phase 2 follows them as written.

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
  that is not locked shows saved pages. Mitigation: sign-out wipes; the app locks itself with a PIN when idle
  and wipes the saved pages after 7 days without reaching the server (phase 4). That is a screen lock, not
  encryption (see phase 4). Staff should use a screen lock on every device that installs the app.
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
- Phase 2 server tests (`test_entries.py`): an entry posts once and a repeat gets the first answer; the same
  id from two people is two entries; a form with errors is refused with the field's label and leaves no row,
  and the corrected entry is accepted; a redirect with an error message is refused; a person without the
  permission, a missing record, month close and payroll are refused; signed out gives `sign_in_needed`; a form
  token that fails is `try_again` and leaves nothing; a crash in the view leaves nothing; the success message
  does not leak to the next page; forms are marked `queue` or `online-only`.
- Checked in a browser with a scratch database: an entry made with the server stopped was sent by itself when
  the server came back (one database row); the same entry id sent twice left one row; a bad entry became
  "Needs attention" with the server's reason while the next entry went through; an entry made after the
  session was ended stayed on the device and was sent after signing in again; sign-out with an unsent entry
  asked first; yesterday's pre-filled date became today on a saved copy; the list works offline and at phone
  width.
- Phase 3a server tests (`test_field_actions.py`): two deliveries from one saved copy are two deliveries; the
  same entry sent twice posts once; a pre-booked delivery posts once and a second tap is refused; a delivery
  after the check-in, from somebody not on the load, or for more than the vehicle holds is refused and leaves
  nothing; a quantity for goods that are gone is refused, online too; the phone's time, a future time, an old
  time and a time before the load was accepted; a month closed meanwhile refuses the entry; accept, check-in,
  settle, issue and edit are refused by the server; the pages listed for saving are only the person's own loads
  on route; every one-time key in the project is named in the middleware. Each fix was removed in turn to check
  that its tests fail without it.
- Checked in a browser: a delivery sent online, the server stopped, the form opened from its saved copy (the
  copy held the used key, the page had a new one), the server started, and a delivery for another customer sent
  from the same page without reloading it became a new delivery.
- Checked in a browser with a scratch database: with the server stopped, two deliveries made from one saved
  copy (the same hidden key in both) were sent by themselves when the server came back and gave two deliveries,
  two sales and one payment, dated with the phone's time; a pre-booked delivery posted once and its repeat went to
  "Needs attention" with the reason. This found that a form with a field called `method` (the payment method)
  broke the page script's form handling, so the entry was sent the ordinary way instead of being kept: the script
  now reads the form's attributes only, and a test guards it.
- Phase 3b server tests (`test_edits.py`): the edit page carries the stamp and is marked to be kept; an edit from
  a current page is sent once and a repeat gets the first answer; an edit from a page saved before the record
  changed is refused and changes nothing; a second edit from the same saved page is refused; no stamp is refused;
  a refused edit can be sent again from a current page; an edit sent online is not checked; the row is locked only
  inside a kept entry; an edit of something that can no longer be edited is refused; changing only an address row
  changes the stamp; the three edits that stay online-only are refused by the server; actions on a record are still
  online-only. Each of the three rules was removed in turn to check that its tests fail without it.
- Checked in a browser with a scratch database: a customer's edit page opened online, the server stopped, the page
  opened from its saved copy and changed, the edit kept; somebody else changed the same customer (outside the
  browser) and the server was started: the edit went to "Needs attention" with the reason and the customer was left
  as the other person had it. A second edit, made the same way to a record nobody else touched, was sent by
  itself and applied. One refresh of the saved pages ran when the server came back (one request for each page); a
  page that stayed open noticed within a minute that the server was back with no browser event in between;
  "Refresh now" refreshed the pages and, with the server stopped, said it could not and kept the old time. The
  menu line and the button were checked at 375 px wide.
- Checked in a browser on a second scratch server where one menu page always fails with a 500: the refresh went
  through all the pages and finished; with the device marked behind, an open page ran exactly one more refresh a
  minute later and then stopped (it did not repeat every minute).
- Not checked: iPhone, Background Sync with every tab closed, several tabs refreshing at once (the browser lock),
  PostgreSQL, a server answering 502 or 503 for real, and real PythonAnywhere.
- Phase 4 tests (`test_device_lock.py`): the lock script is in the head, not deferred, before the page script, with
  the user's id and the settings; the sign-in page and the signed-out fallback carry no user id; the script and the
  style sheet agree on the hidden class; the idle time is judged from stored times and re-checked when the page
  comes back; the PIN is stored only as a salted hash; the wipe event has the same name on both sides; the worker
  has the number of days put in from the setting (7, 30, 0); a saved copy is shown only through the age check; the
  contact time is kept where the wipe cannot delete it; a missing or future time wipes nothing; the notice is a
  503; the page script learns of a wipe and saves the pages again. Four of these rules were removed in turn
  (the note of a wipe, the age check, the page script's check, the wipe after five wrong tries) to check that
  their tests fail without them.
- Checked in a browser with a scratch database: a PIN set from the menu (the stored record holds only a salt and
  a hash); "Lock now" hid the page and left the panel; a wrong PIN said how many tries were left; the right PIN
  unlocked in place with the half-typed form text still in the field; a page opened while locked showed only the
  panel; with the stored time of last use moved back, two open windows locked together within ten seconds and one
  unlock opened both; going back to a page after the idle time showed the panel; five wrong PINs deleted the PIN
  and the saved pages, left the six unsent entries in place and offered only "Sign out"; "Sign out" reached the
  sign-in page and cleared the lock keys; with the time of last contact moved back 8 days and the server stopped,
  a saved page was replaced by the "Saved pages deleted" notice, the page cache was gone and the six unsent
  entries were still there; when the server was started again and the person signed in, the pages were saved
  again (this found that the page script still believed it had them, which is why the worker now notes the time
  of a wipe for it); the lock panel fits at 375 px wide. With `OFFLINE_PIN_REQUIRED=True` the page loaded with only
  the "Set a PIN" panel (no way to cancel), saving a PIN showed the page, "Lock now" and the right PIN showed it
  again with the typed text in place, and "Turn off" was not offered.
- Not checked for phase 4: iPhone, a device where the browser cannot hash, the app switcher picture, and a real
  device that is idle for days.
