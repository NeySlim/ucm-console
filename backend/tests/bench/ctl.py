"""Client of the bench's command channel (stop, kill, start, new-cert), served on the host by scripts/ci/bench.sh.

A request is a file `<n>.req` holding "<verb> <name>\\n", written aside then renamed so the pilot never reads half
of it; the answer is `<n>.done`: `ok`, `refused: ...` or `failed: ...`.
"""
import os
import re
import time

VERBS = ("stop", "kill", "start", "new-cert")


class ChannelError(RuntimeError):
    pass


class Channel:
    def __init__(self, directory, timeout=420.0, interval=0.3):
        self.directory = directory
        self.timeout = timeout
        self.interval = interval

    def _next_number(self):
        taken = [int(m.group(1)) for f in os.listdir(self.directory)
                 if (m := re.fullmatch(r"\.?([0-9]{1,9})\.(req|done)(\.tmp)?", f))]
        return max(taken, default=0) + 1

    def send(self, verb, name):
        """Ask the pilot, wait for its answer; ChannelError unless it is `ok`."""
        if verb not in VERBS:
            raise ValueError(f"unknown verb {verb!r}")
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,40}", name):
            raise ValueError(f"bad name {name!r}")
        n = self._next_number()
        tmp = os.path.join(self.directory, f".{n}.req.tmp")
        with open(tmp, "w", encoding="ascii") as f:
            f.write(f"{verb} {name}\n")
        os.rename(tmp, os.path.join(self.directory, f"{n}.req"))
        done = os.path.join(self.directory, f"{n}.done")
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if os.path.exists(done):
                with open(done, encoding="ascii", errors="replace") as f:
                    answer = f.read().strip()
                if answer != "ok":
                    raise ChannelError(f"{verb} {name}: {answer}")
                return answer
            time.sleep(self.interval)
        raise ChannelError(f"{verb} {name}: no answer in {self.timeout:.0f} s")

    def stop(self, name):
        return self.send("stop", name)

    def kill(self, name):
        return self.send("kill", name)

    def start(self, name):
        return self.send("start", name)

    def new_cert(self, name):
        return self.send("new-cert", name)
