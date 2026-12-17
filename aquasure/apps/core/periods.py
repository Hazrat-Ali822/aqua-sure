"""The date choices offered above reports and lists: quick periods, or any From and To."""

from datetime import date, timedelta

from django import forms
from django.utils import timezone

DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def quick_periods() -> list[tuple[str, date, date]]:
    """(label, first day, last day). "7 days" and "30 days" count today."""
    today = timezone.localdate()
    month_start = today.replace(day=1)
    last_month_end = month_start - timedelta(days=1)
    return [
        ("1 day", today, today),
        ("7 days", today - timedelta(days=6), today),
        ("30 days", today - timedelta(days=29), today),
        ("This month", month_start, today),
        ("Last month", last_month_end.replace(day=1), last_month_end),
    ]


class PeriodForm(forms.Form):
    """From and To on a list page. Either may be empty; an empty form shows every date."""

    start = forms.DateField(label="From", widget=DATE_INPUT, required=False)
    end = forms.DateField(label="To", widget=DATE_INPUT, required=False)

    def dates(self) -> tuple[date | None, date | None]:
        """A date that cannot be read is left out. Reversed dates are swapped."""
        self.is_valid()
        cleaned = getattr(self, "cleaned_data", {})
        start, end = cleaned.get("start"), cleaned.get("end")
        return (end, start) if start and end and start > end else (start, end)


def period_links(params, current, *, all_dates=False, only=()) -> list[dict]:
    """One-click periods that keep the other filters. ``current`` is the (start, end) being shown.

    ``all_dates`` adds a way back to every date, for lists. ``only`` keeps just those labels.
    """
    choices = [choice for choice in quick_periods() if not only or choice[0] in only]
    if all_dates:
        choices.insert(0, ("All dates", None, None))
    links = []
    for label, start, end in choices:
        query = params.copy()
        for name in ("start", "end", "page", "format"):
            query.pop(name, None)
        if start:
            query["start"], query["end"] = start.isoformat(), end.isoformat()
        links.append({"label": label, "url": f"?{query.urlencode()}", "current": current == (start, end)})
    return links


def period_context(params) -> dict:
    """What a list page needs for its date choices: the quick links and the From and To boxes."""
    form = PeriodForm(params)
    start, end = form.dates()
    periods = period_links(params, (start, end), all_dates=True)
    return {
        "periods": periods,
        "custom": not any(link["current"] for link in periods),
        "period_form": form,
    }
