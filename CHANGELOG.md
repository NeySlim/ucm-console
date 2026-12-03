# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

### Added

- Container image and compose examples (SQLite, and PostgreSQL with a required database password): unprivileged fixed user, read-only root file system, data on one volume, key and self-signed certificate made at the first start, no account created, health check on `/health`; `scripts/ci/image-smoke.sh` plays the invariants.
- Instance client: HTTPS only, the certificate checked by the system CAs, a provided CA or a pinned public key before any byte of request, no redirect or proxy followed, loopback, link-local and cloud metadata addresses refused, answers bounded and checked against the shape UCM records, and sixteen typed diagnostics.
- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list with a `reset-access-list` rescue command, and an access policy that refuses any route it does not classify.
- Interface shell: a rail grouped by question with a scope selector, the collector's state and the freshness of what is shown, UCM's Atelier and Aurore themes, English and French, and a phone menu; pages another role may not open are neither listed nor reachable.
- Named operators who sign in with a password and a mandatory TOTP second factor, with backup codes, server-side sessions, CSRF tokens, lockout per account and per address (an IPv6 /64 counted as one), and a fresh code for every sensitive action; `create-admin` makes the first administrator.
- Scopes: a `fleet_viewer` or `fleet_operator` sees, counts and reaches only the instances of their labels or list, an instance outside it answers like one that does not exist, and only a `console_admin` changes a scope, with a fresh code.
- Sign-in pages: password, second factor (app or backup code), and a first sign-in that replaces a temporary password and sets up the second factor before anything else opens. My account changes the password, renews the backup codes and closes the other sessions, each after a fresh code.
- Inventory: an instance is added once its certificate fingerprint is confirmed, with a key refused when wider than `read:instance`, `write:backups`, `write:updates` and `read:settings`; a change of address or trust mode erases the key, removal revokes it on the instance, and labels, a CSV export and every change follow the caller's scope and the audit log.
- Chained audit log: every change made through the console is written with the change itself under one documented set of action codes, can be filtered, verified down to the first entry at fault, and exported as CSV or as JSON that verifies on its own.
- Administration pages for `console_admin`: operators (creation with a scope and a temporary password shown once, role, scope, resets, disabling, closing sessions, with the last-administrator and self guards said before sending), the roles' table, labels and console settings, each change confirmed by a fresh code.
- Audit log page: search, filters by action and outcome, chain verification that names the first entry at fault, each entry shown as text, and CSV or JSON export.
