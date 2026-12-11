"""Run an entry that a device kept offline, once, and answer with JSON the device can act on.

Only requests with the X-Offline-Entry-Id header are touched; every other request passes through
unchanged. The view runs exactly as it does online (same form, same checks, same posting service),
so the rules cannot differ between an entry made online and one made offline. What this adds:

- The view runs in one transaction together with the row that records the entry id. A crash cannot
  leave a posting without its record, and two sends of the same entry cannot both post: the second
  one is stopped by the unique row (or, on PostgreSQL, waits for the first and then stops).
- A refused entry is rolled back completely and leaves no row, so sending it again later is allowed.
- The views answer in different ways (a redirect for success, a redirect with an error message for a
  refused document action, a 400 page for a form with errors). The answer is sorted here, from the
  status code and the messages the view queued, into: sent, refused, sign_in_needed or try_again.
- The messages the view queued are taken, so "Expense added." does not show up on the next page.
- A form that carries a one-time key (to stop a double tap posting twice) gets the entry number as its
  key. A saved copy of the page holds the same key every time it is opened, so two entries made from
  one copy would otherwise look like one, and the second would be dropped without a word.
- The time on the device is put on the request (``request.offline_made_at``) for the views that
  record when something happened, such as a delivery. ``request.offline_entry_id`` tells a view that it
  is running an entry kept on a device: inside this transaction, where it may lock a row, and where a
  page that was saved before the record changed must be refused (the edit views do).
"""

import uuid
from collections.abc import Callable
from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.messages import get_messages
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import OfflineEntry
from .rules import ONLINE_ONLY, entry_mode

ENTRY_ID_HEADER = "HTTP_X_OFFLINE_ENTRY_ID"
MADE_AT_HEADER = "HTTP_X_OFFLINE_MADE_AT"

SENT = "sent"
REFUSED = "refused"
SIGN_IN_NEEDED = "sign_in_needed"
TRY_AGAIN = "try_again"

NOT_ACCEPTED = "Some of the details were not accepted."

# The hidden one-time keys that forms carry. A test lists every such field in the project, so a new
# one cannot be added without being named here.
ENTRY_KEY_FIELDS = ("submission_key", "completion_key")

# A time on the device that is older than this is not trusted (a wrong clock, or a phone that was off
# for weeks): the entry is dated when the server receives it, as an entry made online would be.
MAX_DEVICE_AGE = timedelta(days=14)


class OfflineEntryMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if ENTRY_ID_HEADER not in request.META:
            return self.get_response(request)
        if request.method != "POST":
            return answer(REFUSED, reasons=["Only entries that add something can be sent this way."])
        return self.run_entry(request)

    def run_entry(self, request: HttpRequest) -> HttpResponse:
        try:
            entry_id = uuid.UUID(request.META[ENTRY_ID_HEADER])
        except ValueError:
            return answer(REFUSED, reasons=["This entry has no valid number."])
        if not request.user.is_authenticated:
            return answer(SIGN_IN_NEEDED)
        try:
            resolve(request.path_info)
        except Resolver404:
            return answer(REFUSED, reasons=["This page does not exist any more."])
        if entry_mode(request.path_info) == ONLINE_ONLY:
            return answer(REFUSED, reasons=["This can only be done with an internet connection."])

        with transaction.atomic():
            try:
                with transaction.atomic():
                    entry = OfflineEntry.objects.create(
                        entry_id=entry_id,
                        user=request.user,
                        path=request.path[:255],
                        made_at=device_time(request.META.get(MADE_AT_HEADER, "")),
                    )
            except IntegrityError:
                earlier = OfflineEntry.objects.get(entry_id=entry_id, user=request.user)
                return answer(SENT, message=earlier.message, location=earlier.location, repeat=True)

            request.offline_entry_id = entry_id
            use_entry_number_as_key(request, entry_id)
            request.offline_made_at = trusted_time(entry.made_at)
            response = self.get_response(request)
            outcome = sort_outcome(request, response)
            if outcome["status"] == SENT:
                entry.message = outcome.get("message", "")[:500]
                entry.location = outcome.get("location", "")[:500]
                entry.save(update_fields=["message", "location"])
            else:
                transaction.set_rollback(True)  # nothing of this attempt stays, not even the row
        return answer(**outcome)


def use_entry_number_as_key(request: HttpRequest, entry_id: uuid.UUID) -> None:
    """Make the entry number the one-time key of the form, whatever key the saved page carried."""
    post = request.POST
    names = [name for name in ENTRY_KEY_FIELDS if name in post]
    if not names:
        return
    changed = post.copy()
    for name in names:
        changed[name] = str(entry_id)
    changed._mutable = False
    request._post = changed


def trusted_time(made_at):
    """The device's time for an entry, kept between "a while ago" and now; None when it is not usable."""
    if made_at is None or timezone.is_naive(made_at):
        return None
    now = timezone.now()
    if made_at < now - MAX_DEVICE_AGE:
        return None
    return min(made_at, now)


def device_time(text: str):
    """The time on the device's clock, or None when it is missing or not a time."""
    try:
        return parse_datetime(text)
    except ValueError:
        return None


def answer(status: str, **details) -> JsonResponse:
    # The answer is in the JSON. Only "sign in" has a status of its own: a 5xx for "try again" would be
    # logged as a server error every time a form token is out of date or the server is busy.
    response = JsonResponse({"status": status, **details}, status=401 if status == SIGN_IN_NEEDED else 200)
    response.headers["Cache-Control"] = "no-store"
    return response


def take_new_messages(request: HttpRequest) -> list[tuple[int, str]]:
    """The messages this request queued, removed so they are not shown on a later page."""
    storage = get_messages(request)
    queued = getattr(storage, "_queued_messages", None)
    if queued is None:
        return []
    taken = [(message.level, str(message)) for message in queued]
    queued.clear()
    return taken


def sort_outcome(request: HttpRequest, response: HttpResponse) -> dict:
    new_messages = take_new_messages(request)
    errors = [text for level, text in new_messages if level >= messages.ERROR]
    code = response.status_code
    if code in (301, 302, 303, 307, 308):
        location = response.headers.get("Location", "")
        if urlparse(location).path == reverse("accounts:login"):
            return {"status": SIGN_IN_NEEDED}
        if errors:
            return {"status": REFUSED, "reasons": errors}
        text = " ".join(text for _, text in new_messages)
        return {"status": SENT, "message": text, "location": location}
    if code == 403:
        if not getattr(request, "csrf_processing_done", False):
            return {"status": TRY_AGAIN}  # the form token was not accepted: fetch a fresh one and retry
        return {"status": REFUSED, "reasons": errors or ["You are not allowed to do this."]}
    if code == 404:
        return {"status": REFUSED, "reasons": ["This record does not exist any more."]}
    if code >= 500:
        return {"status": TRY_AGAIN}
    # 400 (a form with errors), 405 and anything else that is not a redirect.
    reasons = errors + form_errors(response)
    return {"status": REFUSED, "reasons": reasons or [NOT_ACCEPTED]}


class _ErrorFinder(HTMLParser):
    """Collects the error texts of a rendered form: per field (with the field's label) and general."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.labels: dict[str, str] = {}
        self.field_errors: list[tuple[str, str]] = []
        self.general: list[str] = []
        self._label_for = ""
        self._label_text: list[str] = []
        self._field_id = ""
        self._field_text: list[str] = []
        self._alert_depth = 0
        self._alert_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "label" and attributes.get("for"):
            self._label_for, self._label_text = attributes["for"], []
        elif tag == "p" and attributes.get("id", "").endswith("-error"):
            self._field_id, self._field_text = attributes["id"][: -len("-error")], []
        elif tag == "div" and self._alert_depth:
            self._alert_depth += 1
        elif tag == "div" and "alert-error" in attributes.get("class", "").split():
            self._alert_depth, self._alert_text = 1, []

    def handle_endtag(self, tag):
        if tag == "label" and self._label_for:
            self.labels[self._label_for] = " ".join("".join(self._label_text).split()).rstrip(" *")
            self._label_for = ""
        elif tag == "p" and self._field_id:
            self.field_errors.append((self._field_id, " ".join("".join(self._field_text).split())))
            self._field_id = ""
        elif tag == "div" and self._alert_depth:
            self._alert_depth -= 1
            if not self._alert_depth:
                text = " ".join("".join(self._alert_text).split())
                if text:
                    self.general.append(text)

    def handle_data(self, data):
        if self._label_for:
            self._label_text.append(data)
        if self._field_id:
            self._field_text.append(data)
        if self._alert_depth:
            self._alert_text.append(data)


def form_errors(response: HttpResponse) -> list[str]:
    content_type = response.headers.get("Content-Type", "")
    if "html" not in content_type:
        return []
    finder = _ErrorFinder()
    finder.feed(response.content.decode(response.charset or "utf-8", errors="replace"))
    found = list(finder.general)
    for field_id, text in finder.field_errors:
        label = finder.labels.get(field_id)
        found.append(f"{label}: {text}" if label else text)
    return found
