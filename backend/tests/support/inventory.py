"""Enrol fake instances through the real routes, as a signed-in console_admin with fresh codes."""
from dataclasses import dataclass

import pytest

from .fake_instance import DEFAULT_NAME, FakeInstance

URL = f"https://{DEFAULT_NAME}"


@dataclass
class Admin:
    env: object
    browser: object
    secret: str

    def code(self):
        return {"X-Fresh-Code": self.env.fresh(self.secret)}

    def add(self, fake, *, name="pki", url=URL, fingerprint=None, trust=None, labels=(), api_key=None, **extra):
        body = {"name": name, "url": url, "api_key": api_key or fake.api_key, "labels": list(labels),
                "fingerprint": fingerprint or fake.certificate.sha256, **extra}
        if trust is not None:
            body["trust"] = trust
        return self.browser.post("/api/v1/instances", json=body, headers=self.code())

    def added(self, fake, **kwargs):
        resp = self.add(fake, **kwargs)
        assert resp.status_code == 201, resp.get_json()
        return resp.get_json()["data"]

    def patch(self, ident, body, code=True):
        return self.browser.patch(f"/api/v1/instances/{ident}", json=body, headers=self.code() if code else {})

    def remove(self, ident, name, code=True):
        return self.browser.delete(f"/api/v1/instances/{ident}", json={"name": name},
                                   headers=self.code() if code else {})


def sign_in_admin(auth, username="dana"):
    _, secret = auth.operator(username)
    browser = auth.browser()
    auth.sign_in(browser, username, secret)
    return Admin(auth, browser, secret)


@pytest.fixture
def admin(auth, app, loopback_seam):
    loopback_seam.install(app)
    return sign_in_admin(auth)


@pytest.fixture
def second_instance(loopback_seam):
    """Another fake instance at https://b.instance.test."""
    with FakeInstance(("b.instance.test",)) as fake:
        loopback_seam.add("b.instance.test", fake)
        yield fake
