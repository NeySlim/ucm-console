"""What the bench itself asks of an instance, with its observer key: never the console's code path."""
import json
import ssl
import time
import urllib.error
import urllib.request


def _context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def call(url, method, path, key=None, body=None, timeout=60):
    """(status, decoded JSON or None)."""
    headers = {"Accept": "application/json"}
    if key:
        headers["X-API-Key"] = key
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, context=_context(), timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    try:
        return status, json.loads(raw.decode() or "null")
    except ValueError:
        return status, None


def key_row(url, observer, key_id):
    return call(url, "GET", f"/api/v2/account/apikeys/{key_id}", observer)


def revoke(url, observer, key_id):
    status, payload = call(url, "DELETE", f"/api/v2/account/apikeys/{key_id}", observer)
    assert status == 200, (status, payload)


def backup(url, observer, password, deadline=600):
    """A manual backup, followed to its end when UCM runs it as a background job."""
    status, payload = call(url, "POST", "/api/v2/system/backup/create", observer, {"password": password})
    assert status in (200, 201, 202), (status, payload)
    job = ((payload or {}).get("data") or {}).get("job") if status == 202 else None
    end = time.time() + deadline
    while job and time.time() < end:
        status, payload = call(url, "GET", f"/api/v2/system/jobs/{job['id']}", observer)
        assert status == 200, (status, payload)
        job = payload["data"]
        if job["state"] not in ("queued", "pending", "running"):
            assert job["state"] == "succeeded", job
            return job
        time.sleep(2)
    assert not job, "the backup job did not end in time"
    return payload


def health(url):
    return call(url, "GET", "/health")
