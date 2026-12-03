"""The period of a report: a calendar month, the previous one by default; the current month stops today."""
import datetime
import re
from dataclasses import dataclass

_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$", re.ASCII)
# no console measured before; also keeps the month before the period within the calendar
FIRST_YEAR = 2000


class PeriodError(ValueError):
    pass


@dataclass(frozen=True)
class Period:
    first: datetime.date
    last: datetime.date  # the month's last day, or today for the month under way

    @property
    def label(self):
        return self.first.strftime("%Y-%m")

    def days(self):
        return [(self.first + datetime.timedelta(days=i)).isoformat() for i in range((self.last - self.first).days + 1)]

    def previous(self):
        end = self.first - datetime.timedelta(days=1)
        return Period(end.replace(day=1), end)


def _month(first, today):
    following = (first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    return Period(first, min(following - datetime.timedelta(days=1), today))


def default_period(today):
    return _month((today.replace(day=1) - datetime.timedelta(days=1)).replace(day=1), today)


def parse(value, today):
    """The Period named `YYYY-MM`; the previous calendar month when nothing is asked."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default_period(today)
    found = _MONTH.match(value.strip()) if isinstance(value, str) else None
    if found is None:
        raise PeriodError("period is a month written YYYY-MM.")
    if int(found.group(1)) < FIRST_YEAR:
        raise PeriodError(f"period is not before {FIRST_YEAR}-01.")
    first = datetime.date(int(found.group(1)), int(found.group(2)), 1)
    if first > today:
        raise PeriodError("period is not in the future.")
    return _month(first, today)
