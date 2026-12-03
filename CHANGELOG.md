# Changelog

All notable changes to UCM Console are listed here.

## [Unreleased]

### Added

- Console base: its own SQLite or PostgreSQL database with numbered migrations, secrets sealed under a key kept outside the database with a `rotate-key` command, HTTPS with a self-signed certificate made at the first start, a network access list and an access policy that refuses any route it does not classify.
- Interface shell: a rail grouped by question with a scope selector, the collector's state and the freshness of what is shown, UCM's Atelier and Aurore themes, English and French, and a phone menu; pages another role may not open are neither listed nor reachable.
