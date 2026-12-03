"""Real sign-in for tests: operators in the base, a clock the test moves, TOTP codes read at that clock."""
import pyotp
import pytest
from flask.testing import FlaskClient

from ucm_console import crypto, settings
from ucm_console.auth import clock, passwords, sessions, store

PASSWORD = "correct horse battery staple"
# a multiple of 30: a test starts at the beginning of a TOTP step
START = 1_800_000_000


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


class Browser(FlaskClient):
    """Keeps the CSRF token the console sends with each new session id, as the interface does."""

    def open(self, *args, **kwargs):
        resp = super().open(*args, **kwargs)
        token = resp.headers.get(sessions.CSRF_HEADER)
        if token:
            self.environ_base["HTTP_X_CSRF_TOKEN"] = token
        return resp

    def cookie(self):
        found = self.get_cookie(sessions.COOKIE)
        return found.value if found else None


class Env:
    def __init__(self, app, clk):
        self.app = app
        self.clock = clk

    def operator(self, username, role="console_admin", password=PASSWORD, enrolled=True, must_change=False,
                 state="active"):
        """An operator in the base; returns (id, TOTP secret or None)."""
        with self.app.app_context():
            with store.transaction() as conn:
                oid = store.create(conn, username, None, "", role, password)
                secret = totp_secret = None
                if enrolled:
                    secret = pyotp.random_base32()
                    totp_secret = crypto.seal(secret)
                store.update(conn, oid, totp_secret=totp_secret,
                             totp_confirmed_at=clock.now() if enrolled else None,
                             must_change_password=1 if must_change else 0, state=state)
        return oid, secret

    def browser(self, address="10.0.0.5"):
        self.app.test_client_class = Browser
        client = self.app.test_client()
        client.environ_base["REMOTE_ADDR"] = address
        return client

    def code(self, secret):
        return pyotp.TOTP(secret).at(self.clock.t)

    def fresh(self, secret):
        """A code of a TOTP step no earlier code of the test has used."""
        self.clock.advance(30)
        return self.code(secret)

    def sign_in(self, client, username, secret, password=PASSWORD):
        resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
        assert resp.status_code == 200, resp.get_json()
        assert resp.get_json()["data"]["state"] == "second_factor"
        resp = client.post("/api/v1/auth/second-factor", json={"code": self.fresh(secret)})
        assert resp.status_code == 200, resp.get_json()
        return resp

    def set(self, key, value):
        with self.app.app_context():
            settings.set(key, value)


@pytest.fixture
def auth(app, monkeypatch):
    clk = Clock(START)
    monkeypatch.setattr(clock, "now", clk)
    # the real cost (600 000 iterations) is checked once, by the create-admin test
    monkeypatch.setattr(passwords, "PASSWORD_METHOD", "pbkdf2:sha256:1000")
    return Env(app, clk)
