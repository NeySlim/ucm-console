# Upgrading

## The rule

The console upgrades its own database: `serve`, `migrate`, `create-admin`, `reset-access-list` and `collector` apply the pending migrations when they start, each in one transaction, and a migration already applied is never run again. No migration is undone: to go back to an earlier version of the console, restore what you saved before the upgrade.

Before every upgrade:

1. Save the console key (`master.key`, or the value of `CONSOLE_KEY_ENCRYPTION_KEY`), apart from the database.
2. Save the database: the data volume (or `console.db` with the console stopped) on SQLite, a dump on PostgreSQL. See Backup in [INSTALL.md](INSTALL.md#docker).
3. Stop every process of the console that uses the database, collectors included, then start the new version.

## Notes by version

0.1-beta is the first release of the console: there is no note yet.
