# Architecture

UCM Console is a Flask application (`backend/ucm_console`) with a React interface (`frontend/`). It keeps its own database and its own encryption key; it never shares state with a UCM instance.

## Processes

`python -m ucm_console serve` applies the pending migrations, makes sure an HTTPS certificate exists (see [INSTALL.md](INSTALL.md)), then runs gunicorn over HTTPS with `CONSOLE_WORKERS` worker processes. Each worker builds the app with `create_app()`.

Other commands:

| Command | What it does |
|---|---|
| `python -m ucm_console migrate` | applies the pending migrations and exits |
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

SQLite is the default; PostgreSQL is used when `CONSOLE_DATABASE_URL` is a `postgresql://` URL (driver psycopg 3). Every test that touches the database runs on both engines: the files listed in `scripts/ci/pg-tests.txt` run again with `CONSOLE_TEST_PG_URL`.

## Migrations

Migrations are numbered files, `backend/ucm_console/migrations/NNN_name.py`, each with an `upgrade(op)` function that calls `op.execute(sql)`. The runner records applied versions in the `_migrations` table. Each migration runs in one transaction on both engines (SQLite included), so a migration interrupted after any statement leaves nothing behind and the next run applies it whole; a migration already applied is never run again.

Migration 001 creates `settings` (key, value) and `sealed_columns`, the registry of the columns that hold sealed secrets.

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
