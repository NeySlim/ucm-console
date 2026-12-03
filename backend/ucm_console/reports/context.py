"""What every report of a request shares: who asks, which instances, which period, in which language."""
import datetime
from dataclasses import dataclass

from ..inventory import store
from ..safe_text import clean

# the console's own version, written in the head of each report
CONSOLE_VERSION = "0.1.0-dev"
NAME_LIMIT = 120


@dataclass
class Context:
    conn: object
    operator: object
    ids: list
    instances: list  # rows of the instances in scope: id, name, url, labels
    labels: list  # the labels the scope covers, as the scope selector names them
    label: str | None  # the one label asked for
    whole_fleet: bool
    period: object
    now: int
    lang: str
    t: object

    @property
    def author(self):
        for field in ("display_name", "username", "name"):
            value = getattr(self.operator, field, None)
            if isinstance(value, str) and value.strip():
                return clean(value, NAME_LIMIT)
        return "-"

    @property
    def produced(self):
        return datetime.datetime.fromtimestamp(self.now, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")

    def scope_text(self):
        """Names the labels the report covers; never the whole fleet for someone limited to part of it."""
        if self.label:
            return self.t("scope.label", label=clean(self.label, NAME_LIMIT))
        if self.whole_fleet:
            return self.t("scope.whole_fleet")
        if self.labels:
            return self.t("scope.labels", labels=", ".join(clean(label, NAME_LIMIT) for label in self.labels))
        return self.t("scope.selected", count=len(self.ids))

    def period_text(self):
        return self.t("period.range", first=self.period.first.isoformat(), last=self.period.last.isoformat())

    def header(self, *extra):
        """The head every report writes, then what is its own."""
        t = self.t
        return [(t("header.scope"), self.scope_text()), (t("header.period"), self.period_text()),
                (t("header.instances"), len(self.ids)), (t("header.author"), self.author),
                (t("header.produced"), self.produced), (t("header.console_version"), CONSOLE_VERSION), *extra]


def load_instances(conn, ids):
    """Name, address and labels of each instance: no key, no secret column is read."""
    found = store.rows(conn, ids)
    tags = store.labels_of(conn, [r["id"] for r in found])
    return [{"id": r["id"], "name": clean(r["name"], NAME_LIMIT), "url": clean(r["url"], 200),
             "labels": tags.get(r["id"], [])} for r in found]
