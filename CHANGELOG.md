# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

### Added

- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list and an access policy that refuses any route it does not classify.
- Named operators who sign in with a password and a mandatory TOTP second factor, with backup codes, server-side sessions, CSRF tokens, lockout per account and per address, and a fresh code for every sensitive action; `create-admin` makes the first administrator.
