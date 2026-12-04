# Architecture

UCM Console is a Flask application (`backend/ucm_console`) with a React interface (`frontend/`). It keeps its own database and its own encryption key; it never shares state with a UCM instance.

## Processes

`python -m ucm_console serve` applies the pending migrations, makes sure an HTTPS certificate exists (see [INSTALL.md](INSTALL.md)), then runs gunicorn over HTTPS with `CONSOLE_WORKERS` worker processes. Each worker builds the app with `create_app()`.

Other commands:

| Command | What it does |
|---|---|
| `python -m ucm_console migrate` | applies the pending migrations and exits |
| `python -m ucm_console collector` | polls the instances in a process of its own (see Collector below) |
| `python -m ucm_console rotate-key` | reseals every stored secret under a new key (see [SECURITY.md](SECURITY.md)) |
| `python -m ucm_console create-admin` | creates a `console_admin` with a temporary password (see [ADMIN_GUIDE.md](ADMIN_GUIDE.md)) |
| `python -m ucm_console reset-access-list` | forgets the network access list stored in the database, so `CONSOLE_ALLOWED_NETWORKS` applies again (see [SECURITY.md](SECURITY.md)) |

A package adds its own commands with `@ucm_console.cli.command(name, help)`; they are registered when the package is imported.

## Data directory

`CONSOLE_DATA_DIR` (default `/var/lib/ucm-console`) holds:

| File | Content |
|---|---|
| `console.db` | the SQLite database, when `CONSOLE_DATABASE_URL` is not set |
| `master.key` | the encryption key, when `CONSOLE_KEY_ENCRYPTION_KEY` is not set (keep it in mode 0600, as `rotate-key` writes it) |
| `master.key.new` | the new key while `rotate-key` runs (mode 0600) |
| `https_cert.pem` | the HTTPS certificate (mode 0644) |
| `https_key.pem` | its private key (mode 0600) |
| `console.lock` | held by `serve` while it runs; `rotate-key` refuses while it is held |

## Two database engines

SQLite is the default; PostgreSQL is used when `CONSOLE_DATABASE_URL` is a `postgresql://` URL (driver psycopg 3). Every test that touches the database runs on both engines: the files listed in `scripts/ci/pg-tests.txt` run again on PostgreSQL (see [CONTRIBUTING.md](../CONTRIBUTING.md#running-the-checks-locally)).

## Migrations

Migrations are numbered files, `backend/ucm_console/migrations/NNN_name.py`, each with an `upgrade(op)` function that calls `op.execute(sql)`. The runner records applied versions in the `_migrations` table. Each migration runs in one transaction on both engines (SQLite included), so a migration interrupted after any statement leaves nothing behind and the next run applies it whole; a migration already applied is never run again.

Migration 001 creates `settings` (key, value) and `sealed_columns`, the registry of the columns that hold sealed secrets.

### Aggregates

`aggregates/daily.py` registers on `after_poll` and merges each written poll into the row of its instance and UTC day (`daily_aggregates`, migration 009, key `(instance_id, day)`): counts are added, end-of-day figures replaced, verdicts keep the worst. The row stores the `last_poll_at` of the poll it was handed, so a replayed hook, or a collector restarted in the day, counts nothing twice. Each poll also adds the time since the instance's previous poll, bounded by twice the longest wait between two polls, to `available_seconds`, `unavailable_seconds` or `unread_seconds` (migration 010) after the poll's `connection_failed` flag and state; the fleet posture report weighs availability by these seconds. `purge.py` deletes days older than 396 under the lease, from the collector's hourly purge.

## Request path

Every request goes through, in order: the client address (read behind the declared proxies), the network access list (every route except `/health`), then the access policy. Every route declares its policy with `@policy(action=…, role=…, scope=…, fresh_code=…)`; a route without a declaration is refused with 403, and a test fails when any rule of the URL map has none. The roles are `fleet_viewer`, `fleet_operator` and `console_admin`, each including the previous one; `public` routes (`/health`, the interface) need no operator.

API routes live under `/api/v1/` and answer `{"data": …}` on success and `{"error": {"code": …, "message": …}}` on error. Paths outside `/api/` serve the built interface (`frontend/dist`), with a fallback to `index.html`.

## Packages

| Package | Role |
|---|---|
| `config`, `db`, `migrate`, `crypto`, `policy`, `settings`, `http`, `audit_sink`, `safe_text`, `tls_bootstrap`, `cli` | the base every other package builds on |
| `auth`, `rbac`, `instance_client`, `inventory`, `collector`, `audit`, `posture`, `alerts`, `aggregates`, `reports` | one feature each; each exposes a blueprint `bp` under `/api/v1`, registered by `create_app` |

Extension points that the feature packages fill without editing the base:

- `policy.set_operator_loader(app, fn)`: who is calling (sessions);
- `policy.set_scope_resolver(app, fn)`: whether a route with `scope='fleet'` or `'instance'` may run; until it is set, those routes are refused. The `rbac` package sets it: a `scope='instance'` route names its instance `<instance_id>`, and a list or count filters on `rbac.visible_instances(operator)` (one instance: `rbac.instance_or_404(operator, id)`). A route that honours the interface's `?scope=<label>` reads `rbac.instances_in_view(operator, label)`, always a subset of the visible instances. `rbac.set_instance_source(app, fn)` lets the inventory give its instances and labels;
- `policy.set_fresh_code_checker(app, fn)`: the second-factor confirmation of `fresh_code=True` routes; until it is set, those routes are refused;
- `audit_sink.set_sink(app, sink)`: where audit entries go; the `audit` package plugs in the chained log. `audit_sink.record(…, conn=conn)` writes the entry in the transaction of the action (on SQLite, a connection opened with `sqlite_immediate=True`), so the action fails when its entry cannot be written;
- `settings.define(key, type, default, bounds)`: a console setting, whose key holds 1 to 100 characters;
- `crypto.register(table, column)`: a column whose values are sealed.

### Instance client

`instance_client` is the only code that talks to an instance. `client_for(app)` gives an `InstanceClient` with `probe(url)`, `read_state(target)`, `verify_key(target)`, `read_own_key(target, key_id)`, `list_keys_legacy(target)`, `revoke_own_key(target, key_id)` and `read_key(target)`. A failure is an `InstanceError` whose `code` is one of sixteen diagnostics (`down`, `timeout`, `connect`, `tlsUntrusted`, `tlsMismatch`, `401`, `403network`, `403allowlist`, `503`, `redirect`, `noRoute` (no state route: UCM older than 3.1), `keyNotFound` (the instance holds no row for the key), `schema`, `tooLarge`, `invalid`, `forbiddenAddress`); its `certificate` holds the certificate presented when the handshake went that far.

The answers it reads are checked against copies of the answers UCM records (`instance_client/contracts/`, with the commit and SHA-256 of each file in `SOURCE`), taken together: a field is required when every recorded case holds it, and may take any type it takes in one of them. `schema.py` lists, with their source, the few fields UCM may also return as null.

The client takes its resolver and connector as parameters; the application reads them from `app.extensions` and otherwise uses the system's. Only the test seam (`backend/tests/support/loopback.py`) sets them: it resolves names reserved for examples (`.test`, `.example`, `example.com`, `example.net`, `example.org`) to 192.0.2.0/24 and connects those addresses to fake instances on the local machine (`backend/tests/support/fake_instance.py`). `backend/tests/support/serve_with_seam.py` serves the console with that seam for the end-to-end tests.

### Collector

The collector polls every instance that has a key and keeps its state. `serve` runs it as a thread of each web worker unless `CONSOLE_COLLECTOR=off`; `python -m ucm_console collector` runs it as a process of its own. However many run, one polls: they share a lease in the `collector_lease` row.

- **Lease.** The holder writes a random token and an end 30 seconds ahead, and renews it every 10 seconds; the others try again at each step and take it over once it has ended. On PostgreSQL the end, the renewal and the takeover are computed on the database server's clock, read in the lease's own transaction, so hosts whose clocks disagree never hold it together; on SQLite, whose file only processes of one host share, the host's clock is used.
- **Writes under the lease.** Every write of the collector (the state of an instance, a transition, the key fields of `instances`, the after-poll callbacks, the purges) runs in a transaction that first checks that its token still holds a lease not yet ended, on the same clock; on PostgreSQL that check locks the lease row until the commit. When it does not, nothing is written, the pass stops and the process waits as a candidate. A poll whose instance was edited or confirmed meanwhile (its `revision` moved) writes nothing either.
- **Cadence.** Each instance has its own schedule: first poll somewhere in the period, then every period (60 seconds by default, `collector.period_seconds`) within 10 % either way; after a failure the interval doubles up to 15 minutes. At most eight polls run at once, each within the instance client's time limits, so a slow instance holds one slot and delays no other. "Poll now" (`poll_requests`) puts an instance at the head of the next step; each request carries a token that the poll serving it clears, so no clock of the web server is compared with the collector's, and a request made during a poll is served by the next one.
- **States.** `instance_state` holds, per instance, the state and its typed cause, since when, the last poll, the last answer, consecutive failures, the next poll, the end of the certificate the instance presented, whether its `instance_id` is confirmed, and the last state it answered, reduced to the fields of its contract with text bounded and control characters escaped. A failure keeps that last answer, which is shown with its age and never as fresh. `state_transitions` gets one row per change of state, with its cause, and keeps them for `collector.retention_days` (30 by default).
- **Suspension.** `tls_mismatch` (the instance presents another public key, or a certificate the trust mode no longer accepts) and `identity_changed` (it reports another `instance_id`) stop every request to the instance until a `console_admin` confirms the certificate or the identity, which moves the instance's `revision`. An instance that reports no usable `instance_id` (none, empty, unprintable, more than 64 characters) leaves the identity unconfirmed and polling goes on.
- **Key.** Once an hour the collector reads its key again (`read_key`): scopes, networks and expiry are refreshed in `instances`, judged as at enrolment, and anything wider than the allow-list is flagged without erasing the key. On UCM 3.1 to 3.4 it also lists the account's keys and flags one it does not hold; on 3.5 and later it never asks for that list.
- **Callbacks.** `collector.after_poll(callback)` registers `callback(instance, state, outcome)`, run after each poll whose result was written; one that raises is logged and the others still run. Every callback of a poll reads its instant from `outcome.polled_at`, never the clock, and opens each write with `outcome.guard(conn)`, which refuses it once the poll's lease is gone.
