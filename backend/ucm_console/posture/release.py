"""UCM versions (Major.Build) and the current version of the fleet, per update channel."""
import re
from dataclasses import dataclass

from ..safe_text import clean

_FORM = re.compile(r"^v?(\d{1,4})\.(\d{1,6})(?:-(?:rc(\d{1,4})|(dev)))?$")
_DEV, _RC, _FINAL = 0, 1, 2


@dataclass(frozen=True, order=True)
class Version:
    major: int
    build: int
    stage: int
    number: int

    @property
    def effective_build(self):
        """A pre-release (-rcN, -dev) counts as the build before it."""
        return self.build if self.stage == _FINAL else self.build - 1


def parse(value):
    """The Version of `M.B`, `vM.B`, `M.B-rcN` or `M.B-dev`; None for anything else."""
    if not isinstance(value, str):
        return None
    found = _FORM.match(value.strip())
    if not found:
        return None
    major, build, rc, dev = found.groups()
    if rc is not None:
        return Version(int(major), int(build), _RC, int(rc))
    if dev is not None:
        return Version(int(major), int(build), _DEV, 0)
    return Version(int(major), int(build), _FINAL, 0)


def _channel(data):
    channel = data.get("update_channel")
    return clean(channel, 40) if isinstance(channel, str) and channel.strip() else None


def current_versions(answers):
    """`answers`: (instance id, last state data) of the whole fleet.

    Returns ({channel: {"version", "source", "instance_id"}}, flagged): per channel the highest announced
    `update.latest_version`, else the highest running `version`; a value not of UCM's form is ignored and
    flagged as {"instance_id", "field", "value"}."""
    announced, running, flagged = {}, {}, []
    for ident, data in sorted(answers, key=lambda a: a[0]):
        if not isinstance(data, dict):
            continue
        channel = _channel(data)
        update = data.get("update") if isinstance(data.get("update"), dict) else {}
        for field, value, into in (("update.latest_version", update.get("latest_version"), announced),
                                   ("version", data.get("version"), running)):
            if value is None:
                continue
            parsed = parse(value)
            if parsed is None:
                flagged.append({"instance_id": ident, "field": field, "value": clean(str(value), 40)})
                continue
            if channel is None:
                continue
            best = into.get(channel)
            # the lowest id wins a tie: the same fleet always names the same source
            if best is None or parsed > best[0]:
                into[channel] = (parsed, value.strip(), ident)
    out = {}
    for channel in sorted(set(announced) | set(running)):
        source, (_, value, ident) = ("announced", announced[channel]) if channel in announced \
            else ("running", running[channel])
        out[channel] = {"version": clean(value, 40), "source": source, "instance_id": ident}
    return out, flagged
