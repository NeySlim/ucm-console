# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

## [0.1-beta] - 2026-12-04

### Added

- The ten languages of UCM in the interface and the reports (en, fr, de, es, it, ja, pt, ru, uk, zh): a language is offered, in the menu and for `lang` and `Accept-Language`, only when it has every string English has; `npm run check:i18n` checks keys, parameters and the plural forms of each language.
- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list with a `reset-access-list` rescue command, and an access policy that refuses any route it does not classify.
- Container image and compose examples (SQLite, and PostgreSQL with a required database password): unprivileged fixed user, read-only root file system, data on one volume, key and self-signed certificate made at the first start, health check on `/health`.
- Published image `ghcr.io/neyslim/ucm-console:<version>` for amd64 and arm64, smoke-tested before each release; `latest` only for a release without a suffix.
- Interface: a rail grouped by question with a scope selector and the collector's state, UCM's Atelier and Aurore themes, and a phone menu; pages another role may not open are neither listed nor reachable.
- Sign-in: named operators with a password and a mandatory TOTP second factor with backup codes, set up at the first sign-in, server-side sessions, CSRF tokens, lockout per account and per address, and a fresh code for every sensitive action; `create-admin` makes the first administrator, and My account changes the password, renews the backup codes and closes sessions.
- Roles and scopes: `fleet_viewer`, `fleet_operator` and `console_admin`; the first two see, count and reach only the instances of their labels or list, an instance outside the scope answers like one that does not exist, and only a `console_admin` changes a scope, with a fresh code.
- Administration pages for `console_admin`: operators, the roles' table, labels, backup objectives and console settings, each change confirmed by a fresh code, with the last-administrator and self guards said before sending.
- Instance client: HTTPS only, the certificate checked by the system CAs, a provided CA or a pinned public key before any byte of request, no redirect or proxy followed, loopback, link-local and cloud metadata addresses refused, and answers bounded and checked against the shape UCM records.
- Enrolment: a three-step wizard (address, certificate fingerprint to confirm, then the key and a fresh code) that refuses a key wider than `read:instance`, `write:backups`, `write:updates` and `read:settings`, with one sentence per diagnostic; a change of address or trust mode erases the key, and removal revokes it on the instance and erases everything the console kept about it.
- Collector: every instance polled once a period by a single collector that holds a lease in the database, with ten states and their history, polling stopped on a changed certificate or identity until an administrator confirms it, the key read again every hour, and "Poll now".
- Instances page and instance page: the inventory of the scope grouped by environment, by client or flat, with its CSV export, and for each instance its posture, cluster nodes, readiness checks, identity, console link (key prefix, never the key) and the last 30 days of state changes.
- Posture: a verdict per dimension for each instance with a phrase code, `unread` whenever the data was not freshly read, and the queue "To handle" of dated causes, on the caller's scope; the Overview page shows tiles, the queue, the expiry horizon, versions in use and the posture matrix (`docs/POSTURE.md`).
- Fleet views Expiry, Backups and Versions on the chosen scope, and backup objectives per label (the strictest wins, 7 days by default, `env:production` preset to 24 hours) changed by a `console_admin` with a preview of the verdicts it turns.
- Alerts: one per cause of the queue "To handle", opened after three concordant reads and closed by itself after three reads without the cause; an operator acknowledges it on the Alerts page, and the rail counts those not yet acknowledged (`docs/ALERTS.md`).
- Daily aggregates: per instance and UTC day, polls, answers, version, backup age against its objective, the worst verdict of each dimension and the time found available, kept 13 months and read by `GET /aggregates`; no text from an instance is stored.
- Reports in PDF and CSV for a scope or one label of it and a calendar month, in the languages of the interface: fleet posture with the availability weighted by time and the days with a backup within objective and on the current release, expiry forecast, backup evidence, release currency and, for `console_admin`, console activity with the audit chain verified; a preview gives the same figures (`docs/REPORTS.md`).
- Chained audit log of every change made through the console, with an Audit log page to search, filter and verify the chain down to the first entry at fault, and CSV or JSON exports, the JSON verifiable on its own.
- Bench of real UCM instances (`scripts/ci/bench.sh`): the state contract, key reading, enrolment, collector states and removal are verified against UCM 3.1, 3.4 (SQLite, PostgreSQL, two-node cluster) and 3.5, and the refusal of a 3.0 (`docs/COMPATIBILITY.md`).
- Documentation: a table of contents (`docs/README.md`), upgrade rules (`docs/UPGRADE.md`), and in `docs/SECURITY.md` what the console holds, what its key can do on each generation of UCM, what a compromise is worth, how to cut the console off from an instance and how to report a vulnerability.
