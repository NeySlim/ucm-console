# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

### Added

- Collector: every instance is polled once a period (jittered, eight at a time, backing off on failure) by a single collector that holds a lease in the database, on the database clock on PostgreSQL; ten states with a typed history, a certificate or identity change that stops polling until confirmed, the key read again hourly, "poll now", and `python -m ucm_console collector` to run it apart.
- Container image and compose examples (SQLite, and PostgreSQL with a required database password): unprivileged fixed user, read-only root file system, data on one volume, key and self-signed certificate made at the first start, no account created, health check on `/health`; `scripts/ci/image-smoke.sh` plays the invariants.
- Instance client: HTTPS only, the certificate checked by the system CAs, a provided CA or a pinned public key before any byte of request, no redirect or proxy followed, loopback, link-local and cloud metadata addresses refused, answers bounded and checked against the shape UCM records, and sixteen typed diagnostics.
- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list with a `reset-access-list` rescue command, and an access policy that refuses any route it does not classify.
- Interface shell: a rail grouped by question with a scope selector, the collector's state and the freshness of what is shown, UCM's Atelier and Aurore themes, English and French, and a phone menu; pages another role may not open are neither listed nor reachable.
- Named operators who sign in with a password and a mandatory TOTP second factor, with backup codes, server-side sessions, CSRF tokens, lockout per account and per address (an IPv6 /64 counted as one), and a fresh code for every sensitive action; `create-admin` makes the first administrator.
- Scopes: a `fleet_viewer` or `fleet_operator` sees, counts and reaches only the instances of their labels or list, an instance outside it answers like one that does not exist, and only a `console_admin` changes a scope, with a fresh code.
- Sign-in pages: password, second factor (app or backup code), and a first sign-in that replaces a temporary password and sets up the second factor before anything else opens. My account changes the password, renews the backup codes and closes the other sessions, each after a fresh code.
- Inventory: an instance is added once its certificate fingerprint is confirmed, with a key refused when wider than `read:instance`, `write:backups`, `write:updates` and `read:settings`; a change of address or trust mode erases the key, removal revokes it on the instance, renaming or deleting a label needs a fresh code, and labels, a CSV export and every change follow the caller's scope and the audit log.
- Inventory: an instance is added once its certificate fingerprint is confirmed, with a key refused when wider than `read:instance`, `write:backups`, `write:updates` and `read:settings`; a change of address or trust mode erases the key, removal revokes it on the instance, and labels, a CSV export and every change follow the caller's scope and the audit log.
- Add wizard in three steps (address, certificate fingerprint to confirm, then the key and a fresh code), with one sentence per diagnostic, blocking refusals and warnings that do not block; boxes to edit an instance, replace its key, review a changed certificate or identity, and remove it with its name typed and a fresh code.
- Chained audit log: every change made through the console is written with the change itself under one documented set of action codes, can be filtered, verified down to the first entry at fault, and exported as CSV or as JSON that verifies on its own.
