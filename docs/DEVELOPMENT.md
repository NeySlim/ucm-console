# Development

## Running the interface

The interface is a React application in `frontend/`, built with Vite.

```sh
cd frontend
npm ci
npm run dev        # development server; /api is sent to CONSOLE_DEV_API (default https://127.0.0.1:9443)
npm run build      # frontend/dist, served by the console (CONSOLE_FRONTEND_DIST)
npm run lint
npm test           # unit tests (Vitest)
npm run check:i18n # strings, see below
```

Start a console for the development server with `python -m ucm_console serve` (see [INSTALL.md](INSTALL.md)); its certificate is self-signed, which the development proxy accepts.

## Layout

| Path | Content |
|---|---|
| `src/shell/` | the frame of every page: rail, scope selector, top bar, account menu, phone menu, collector state |
| `src/components/` | shared components: `Verdict`, `StateBadge`, `PageHeader`, `Card`, `Tile`, `DataTable`, `Chips`, `EmptyState`, `Dialog`, `Toast`, `Field`, `Ago`, `NotFound` |
| `src/pages/<zone>/index.jsx` | one page per zone, loaded by `src/routes.jsx` |
| `src/routes.jsx` | every route; a route ending in `/*` lets its zone draw sub-routes without editing this file |
| `src/api/client.js` | every call to the console's API |
| `src/scope/` | the scope chosen by the operator |
| `src/i18n/` | strings, one file per zone and language |
| `src/styles/` | UCM's tokens and base styles (copied), the console's own rules (`console.css`) |

Who reaches which page is written once, in `src/shell/access.js`: the rail does not render an entry the operator's role may not open, and the route answers with the common "not found" page. The server refuses the same requests on its side.

A rail entry shows a counter when a file `src/shell/<name>Count.jsx` calls `registerCounter(entryId, Component)` from `src/shell/counters.js`; such files are loaded without editing the rail.

## Talking to the API

`src/api/client.js` prefixes `/api/v1`, returns the `data` of `{"data": …}`, throws an `ApiError` (`status`, `code`, `message`) for `{"error": {"code", "message"}}`, and on a 401 sends the browser to `/sign-in?next=<path>`. Writes (any method but `GET`, `HEAD`, `OPTIONS`) carry the session's CSRF token in the `X-CSRF-Token` header. The chosen scope is added to every call as the `scope` query parameter (nothing for the whole fleet); pass `{ scope: false }` for a call that is not about instances.

The shell reads two routes:

- `GET /api/v1/auth/session`: `{ operator: { username, name, role }, scope: { whole_fleet, instances, labels: [{ name, instances }] }, csrf_token }`;
- `GET /api/v1/collector`: `{ state: "running" | "late" | "stopped", last_round_at, period_seconds, instances: { answering, total } }`, counted in the chosen scope. The shell reads it again every 30 seconds and whenever the scope changes.

Nothing that comes from the API is inserted as HTML: every value is rendered as text by React.

## Theme, language and scope

The families (Atelier, Aurore) and modes (System, Dark, Light) are UCM's, applied as `data-theme` and `data-mode` on `<html>`. The theme, the language and the scope chosen are kept in the browser's local storage and survive a reload; the scope is kept per operator and is ignored when it is no longer in the operator's scope. When the storage is not available, the interface works with the defaults. At the first visit the language is the first of the browser's languages that the console has, else English.

## Adding strings

Strings live in `src/i18n/locales/<language>/<zone>.json`, one file per zone (`shell`, `common`, then one per page zone). A new file is loaded without editing `src/i18n/index.js`. The code names every key in full, with its zone: `t('shell:nav.overview')`, never a key built at run time; a map of keys (`{ up: 'common:state.up' }`) is the way to pick one by value.

`npm run check:i18n` fails when a key of `en` is missing in another language or holds other `{{parameters}}`, when a counted key lacks a plural form of the language (`one` and `other` for en, fr, de, es, it and pt; `one`, `few`, `many` and `other` for ru and uk; `other` alone for ja and zh), when the code names a key that has no English text, when a key is never named by the code, or when a text holds an em dash. `npm run check:i18n -- --all` also demands the ten languages. In French, a certification authority is an "AC".

### Adding a language

The console speaks the ten languages of UCM: en, fr, de, es, it, ja, pt, ru, uk, zh. A language is offered only when complete: `src/i18n/index.js` leaves out of the menu (and of language detection) one that lacks a key or a zone of English, and `reports/texts.py` does the same for `lang` and `Accept-Language`. A language is therefore offered only with all its files: in the interface once every zone of `en` has its file, in the reports once its report file holds every key, and until then a report asked in it comes out in the next language of `Accept-Language`, else in English. To write one, add `frontend/src/i18n/locales/<language>/<zone>.json` for every zone of `en` and `backend/ucm_console/reports/locales/<language>.json`, keeping keys, `{{parameters}}` (`{parameters}` in the reports) and plural forms as above, then run `npm run check:i18n -- --all`, the backend `tests/test_reports_locale.py` and `e2e/languages.spec.js`. The PDF fonts cover the ten languages (`backend/ucm_console/reports/fonts/`); a missing glyph is a code change, not a translation one.

## Styles copied from UCM

`src/styles/tokens.css`, `preflight.css`, `primitives.css`, the fonts and licences in `public/fonts/` and `public/favicon.svg` are copies of UCM's files, unchanged. `src/styles/SOURCE` names the UCM commit and each file. To check the copies against a clone of UCM:

```sh
scripts/check-ucm-styles.sh <path of an UCM clone>
```

It prints each file that differs or is missing and exits with 1; to take newer files, copy them again and update the commit in `SOURCE`. `console.css` holds the console's own rules (rail, scope, top bar, states, tables, tiles) on UCM's tokens only; it defines no colour of its own.

## End-to-end tests and captures

```sh
scripts/ci/e2e.sh [test files or names]
```

The script builds the interface, installs Playwright's Chromium unless `CONSOLE_E2E_CHROMIUM` names one, and runs `playwright test`. `CONSOLE_E2E_MODE` chooses what runs:

- `static`: the built interface is served alone by `vite preview` with the console's Content-Security-Policy, and Playwright answers every `/api/v1` call (`e2e/support/static.js`). It needs Node only.
- `real`: the console itself, for `e2e/auth.spec.js`, `e2e/account.spec.js`, `e2e/enroll.spec.js` and their `shots-` files. The script makes a new data directory and key, runs `python -m ucm_console migrate`, creates a first `console_admin` with `create-admin` (its random temporary password goes to the tests through `CONSOLE_E2E_ADMIN_PASSWORD`), serves the console over HTTPS on `127.0.0.1` (`CONSOLE_E2E_CONSOLE_PORT`, 8443 by default) through `backend/tests/support/serve_with_seam.py`, and removes it all at the end. It needs the backend's Python and test dependencies (`CONSOLE_E2E_PYTHON` names the interpreter) and `curl`.

The console runs there with twelve fake instances, `https://enroll-01.example.com` to `enroll-12.example.com`, reached through the loopback seam: the address guard stays whole, so `https://127.0.0.1:…` is still refused. Their manifest (`CONSOLE_E2E_MANIFEST`) gives each one's API key, certificate fingerprint and public key hash; the control channel (`CONSOLE_E2E_CONTROL`, `e2e/support/enroll.js`) gives one a new certificate, other scopes or another `instance_id`, and counts the requests that carried its key. Each fake reports an `instance_id` of its own, and each test takes fake instances no other test uses.
- `fleet`: the real console in front of the simulated fleet (below), for `e2e/fleet.spec.js` and `e2e/shots-grid.spec.js` (common grid), `e2e/overview.spec.js` and `e2e/shots-overview.spec.js` (Overview), `e2e/instances.spec.js` and `e2e/shots-instances.spec.js` (Instances and an instance's page), `e2e/posture-views.spec.js`, `e2e/objectives.spec.js` and `e2e/shots-posture.spec.js` (Expiry, Backups, Versions and the backup objectives), `e2e/alerts.spec.js` (Alerts); the list is `FLEET_SPECS` of `playwright.config.js`. `e2e/shots-alerts.spec.js` is the project `fleet-at-rest`, played before every other fleet spec: it shoots the alerts on the fleet as `enroll.py` left it, twice, and both passes give the same files; when it fails, the fleet specs that depend on it are skipped. `e2e/shots-grid.spec.js` is the project `fleet-grid`, played once every other fleet spec is done: they stop an instance or turn a backup off for a while, and the grid compares two runs on the fleet at rest. A run limited to some of these files sets `CONSOLE_E2E_MODE=fleet`. A run of `e2e/shots-grid.spec.js` alone first plays every fleet spec it depends on; add `--no-deps` to play the grid only.
- `all` (the default): `static` and `real`, then `fleet` with a console started again in front of the simulated fleet; given test files or names, `static` and `real` only.

In the real mode, each test starts from nothing another test left: it creates its own accounts with `create-admin` (`e2e/support/real.js`) and sends its requests from an address of its own in `X-Forwarded-For`, which the console reads because the script declares `127.0.0.1` as a trusted proxy. Lockouts, rate limits and spent codes therefore never cross tests. TOTP codes are computed by the tests from the key the console shows.

Captures use the common grid of `e2e/support/shots.js`: 1440 px in Atelier dark (en), Atelier light (fr), Aurore dark (fr) and Aurore light (en), 390 px in Atelier light (en) and Aurore dark (fr). Each capture fails on a console error or a horizontal scroll. Files are named `<screen>-<theme>-<mode>-<language>[-390].png` and written to `frontend/test-results/shots/`. A zone takes its screens in `e2e/shots-<zone>.spec.js`.

### The simulated fleet

`CONSOLE_E2E_MODE=fleet scripts/ci/e2e.sh` serves the twelve instances of the mockup as fake UCM instances (`e2e/fleet/fleet.json`, started by `e2e/fleet/serve.py` on `backend/tests/support/serve_with_seam.py`), enrols them by the console's API (`e2e/fleet/enroll.py`: labels such as `env:production` and `client:a`, the operators `fleet_operator` limited to `client:a` and `fleet_viewer` on the whole fleet), puts each in the state the mockup shows and waits for the collector's rounds through `POST /instances/<id>/poll`. No row is written to the base. Names, versions, install families, databases, cluster nodes, FIPS, backups and key and certificate expiries come from the mockup; what the instance state contract does not carry (CA names and hierarchy, CRLs, issued certificates, baseline gaps, approvals, retention, off-host copy, HSM) is not simulated. Dates are relative to the launch, so a key "9 days" from its end is so at every run. The hosts are names reserved for examples (`example.com`, `example.net`, `example.org`, the `.example` TLD), reached through the loopback seam, never an address.

The enrolment's accounts (the administrator and the two operators, each with a TOTP secret and backup codes) are written to the file named by `CONSOLE_E2E_FLEET`; `e2e/support/fleet.js` claims one backup code per sign-in, under a lock, so specs running in several processes never spend one twice.

To change an instance while the console runs, send a command on the control channel (`change(host, 'stop')` in `fleet.js`, or write `<n>.req` in `CONSOLE_E2E_CONTROL`): `stop` and `start` (the instance accepts the connection and never answers), `mode HOST up|maintenance|degraded|refused|no_route|down|certificate_changed`, `new-cert`, `backup HOST unscheduled|scheduled` (its scheduled backup off and never run, or back as the fleet file says). A node the cluster reports late is `stale` with a heartbeat 8 minutes old (UCM reports it from about the 3rd to the 15th minute, then drops it). The collector declares an instance `down` at its third consecutive failure: `waitRound` in `fleet.js` waits for one pass at a time.

Captures of the grid take the browser's clock stopped at the moment of the run, motion off and animations disabled; `mask` paints the date zone over, so two runs compare equal by SHA-256 (`e2e/shots-grid.spec.js`, whose files take the prefix `grid-` so they never overwrite a zone's captures of the same screen; the shell's captures of `e2e/shots-shell.spec.js` take `shell-` for the same reason).

## Testing against real UCM instances

```sh
scripts/ci/bench.sh [backend test files]
```

The bench proves against real UCM instances what the tests with fake instances assume. It runs on a host with Docker and Compose, never in a container, and starts the instances of `scripts/bench/plan.json` with `docker compose`:

| Name | UCM | Database | Form |
|---|---|---|---|
| `old` | 3.1, the oldest supported | SQLite | one node |
| `stable` | 3.4, the latest stable release | SQLite | one node |
| `pg` | 3.4 | PostgreSQL | one node |
| `ha` | 3.4 | PostgreSQL | two nodes behind HAProxy |
| `next` | the newest tag of the lock (3.5), or a build of UCM's development branch | SQLite | one node |
| `legacy` | 3.0, not supported | SQLite | one node |

`next` runs the image named by `CONSOLE_UCM_DEV_IMAGE` (a build of UCM's development branch), else the newest tag of `scripts/bench/images.lock` (3.5 today). A new release is declared in the lock, with its digest; the lock's newest tag may not be older than 3.5.

`scripts/bench/seed.py` then prepares each instance through its API: it signs in the initial administrator with the run's password, changes that password, creates a CA, turns the scheduled backup on and makes the keys of the tests (`read:instance`, the Instance management (fleet console) preset, one too wide, one without `read:instance`, one limited to a network the bench does not use, one that expires, which the script then ages in the instance's database because UCM's API takes no past expiry). Finally `backend/tests/bench/` runs in a test container of the run's network, with an in-process console that reaches the instances through the instance client, and the collector's own poll function, the one `python -m ucm_console collector` runs.

Tests stop, kill, restart or give a new certificate to an instance through the command channel the script serves (`backend/tests/bench/ctl.py`). Everything is named after `CONSOLE_RUN_PREFIX` and labelled `CONSOLE_RUN_LABEL` (random when unset); no port is published, the network is internal, no container gets the Docker socket, the run's passwords and keys are masked in the output, and everything is removed at the exit.

Outside the bench these tests are skipped, with the reason. With `BENCH_REQUIRED=1`, which `bench.sh` sets unless run with `BENCH_REQUIRED=0`, a skipped test fails: an instance missing from the plan or a key the seed did not make never passes as green. What the bench found about UCM is in [COMPATIBILITY.md](COMPATIBILITY.md).

## The administrator's journey in a browser

```sh
scripts/ci/bench.sh tests/journey.py     # the journey alone; without argument it runs first, then the plan's tests
```

`frontend/e2e/journey/journey.spec.js` plays, in one browser context and in order, what an administrator does from the first start to the removal of an instance, against the bench's real UCM instances and the console as `Dockerfile` builds it (the plan's `journey` names the spec). The console runs in its own container of the run's network with its collector; its first administrator is made with the CLI of the image, as the README says, and the journey then does the rest through the interface:

- first sign-in, own password, second factor and backup codes;
- the add wizard on the SQLite instance (the fingerprint it shows is the one `seed.py` read on the instance), then the PostgreSQL instance and the two-node cluster, whose page lists both nodes;
- a key that reaches more than the console needs is refused, naming the scope;
- the overview: three instances answering and their six marks; the same page in French;
- an instance is stopped through the command channel: the collector, set to a ten-second period from the settings page, opens the alert after three reads, the overview queue lists it, an operator acknowledges it, and starting the instance again closes it by itself; the alert is waited for by reloading the page only, never by asking for a read, so the ten-second period is what the journey waits on (a stopped instance is read after twice, four, eight and sixteen times that period);
- a backup run on the instance by UCM's own API moves its verdict to within objective on the Backups page, and the date of its newest archive is later than before the run;
- an operator limited to one label signs in from a second browser context and sees that instance only;
- the 3.1 instance shows its legacy sentence in the checks, then is removed by name and code, and its key no longer opens anything on the instance;
- the audit log lists those steps and its chain verifies, and the browser console held no error other than the 400 the add wizard turns into a message for a key that reaches too much. The reads the journey asks for by the button of an instance are at least ten seconds apart, so the console never answers 429.

The journey calls no route of the console directly: UCM's API only makes a backup and reads whether a removed key is refused. It uses a key of its own per instance (`journey` in `seed.py`) and runs before the pytest files, which stop and renew instances. `BENCH_JOURNEY_COLLECTOR=off` starts the console without its collector: the journey then fails at the first read of an added instance, which is the proof that it depends on the collector.

The browser image is the Node image with Chromium and the frontend's locked dependencies, built once per run before the instances start; the journey's configuration is `frontend/playwright.journey.config.js`, apart from the other end-to-end projects.

## Scope leak probe

Every backend route that shows instances is played through `assert_no_leak(client, path)` of `backend/tests/support/scope_probe.py`, with a fleet where the chosen label holds some instances and not others. The probe signs in an operator limited to that label, plays the route, then plays it again with `?scope=` naming an unknown label and each label of the fleet. It fails on a name, an address, a path or an identifier of an instance outside the scope, in the body, the decoded JSON or the headers, and on a count of instances larger than the scope. A JSON key equal to the identifier of an instance outside the scope is read as a table indexed by instance, whatever its parent. An answer that is a bare list of integers, under `data` or alone, is read as a list of instance identifiers.

An integer is read as a count of instances when its key is `total`, `count`, `answering` or ends in `_total` or `_count`, when a key above it starts with `by_`, or when its key names instances. A number that counts something else is declared with `not_counts`, the key names whose integers, and those of everything under them, are not counts of instances; identifiers under them are still checked:

- inventory: per-instance counters such as `certificates_total` in a row;
- posture: the certificate authority counts of an instance (`cas`: `total`, `active`, `expiring_*`);
- alerts: the number of alerts and its split by severity (`total`, `by_severity`).

```python
assert_no_leak(client, "/api/v1/alerts/count", not_counts=("total", "by_severity"))
```

A table whose keys are buckets rather than instances (days before expiry, as in `{"expiring_within": {"30": 2}}`) is declared with `not_ids`, the key names whose own keys are not identifiers of instances; the values under them are still checked.

## Dependency locks

The CI installs Python dependencies with `pip install --require-hashes` from `backend/requirements.lock` (runtime) and `backend/requirements-dev.lock` (runtime and tools). Both hold exact versions and hashes, and both are generated, never edited by hand.

To change a dependency:

1. Edit `backend/requirements.txt` or `backend/requirements-dev.txt`. A lot that works in parallel declares its packages in `backend/requirements.d/<LOT>.txt` instead, and they are folded into `requirements.txt` at integration.
2. Install [uv](https://docs.astral.sh/uv/) and run `bash scripts/ci/lock.sh`. It keeps the versions already locked and only moves what you changed.
3. Commit the sources and the two locks together.

`scripts/ci/check-locks.sh` fails the `hygiene` job when a lock no longer matches its source files (each lock records a digest of them) and when a `requirements.d/*.txt` fragment is still there.
