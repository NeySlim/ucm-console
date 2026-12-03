# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

### Added

- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list and an access policy that refuses any route it does not classify.
- Chained audit log: every change made through the console is written with the change itself, can be filtered, verified down to the first entry at fault, and exported as CSV or as JSON that verifies on its own.
