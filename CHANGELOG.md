# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

### Added

- Instance client: HTTPS only, the certificate checked by the system CAs, a provided CA or a pinned public key before any byte of request, no redirect or proxy followed, loopback, link-local and cloud metadata addresses refused, answers bounded and checked against the shape UCM records, and fifteen typed diagnostics.
- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list and an access policy that refuses any route it does not classify.
