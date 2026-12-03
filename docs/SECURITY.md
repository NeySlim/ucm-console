# Security

## What the console stores and how it is encrypted

The console keeps its own database (SQLite or PostgreSQL). Secrets in it, such as the API key the console holds for each instance, are sealed with Fernet (AES-128-CBC with HMAC-SHA256, both FIPS-approved primitives) under the console encryption key. Everything else in the database is stored in clear.

The key is never written to the database. It comes from one place:

- `CONSOLE_KEY_ENCRYPTION_KEY`, a Fernet key (32 bytes, URL-safe base64), or
- `master.key` in the data directory, when the variable is not set.

When the variable is set, `master.key` is not read, even if the variable holds a wrong key. Keep the key out of the backups of the database: the database alone gives no secret, the database and the key give them all.

At start, the console checks every registered sealed column:

- no sealed value anywhere: it starts, with or without a key;
- sealed values and no key: it refuses to start;
- sealed values that the configured key does not open: it refuses to start.

The same check runs for `migrate`, `rotate-key` and `serve`. Neither the key nor a database password appears in the start logs, nor in the error printed or raised when the database cannot be reached.

### Rotating the key

`python -m ucm_console rotate-key` draws a new key and reseals every value of every registered column in one database transaction. If anything fails, the transaction is rolled back and the old key still opens everything.

- Key in `master.key`: the new key is first written to `master.key.new` (mode 0600), the database is resealed, then `master.key` is replaced and the old key is gone.
- Key in `CONSOLE_KEY_ENCRYPTION_KEY`: give `--new-key-file <path>`; the new key is written there (mode 0600) before the database changes. Set the variable to it before the next start.

The command never prints the key. Database archives taken before the rotation open only with the old key: keep it with them or destroy both.

## HTTPS

The console serves HTTPS itself. A certificate and key given by `CONSOLE_TLS_CERT` and `CONSOLE_TLS_KEY`, or placed in the data directory as `https_cert.pem` and `https_key.pem`, are used as they are. Otherwise a self-signed certificate (P-256) is created at the first start, its key in mode 0600, and kept for every later start; an existing file is never overwritten. The private key never appears in a log.

## HTTP protections

Every response carries `Content-Security-Policy` (no inline script or style, `frame-ancestors 'none'`), `Referrer-Policy: no-referrer`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff` and `X-Frame-Options: DENY`; API responses add `Cache-Control: no-store`.

## Network access list

The setting `access.allowed_networks` limits which client addresses reach the console; `/health` stays reachable from anywhere for health probes. An empty list lets every address in. Its default is `CONSOLE_ALLOWED_NETWORKS`. Changing it through the API needs `console_admin` and a fresh second-factor code, and a list that would exclude the caller's own address is refused.

Behind a reverse proxy, declare it in `CONSOLE_TRUSTED_PROXIES`: the console then reads `X-Forwarded-For` from the right and stops at the first address that is not a declared proxy. The header is ignored when the connection does not come from a declared proxy, and a malformed entry makes the address unknown, which the access list refuses.

## Access policy

Every route declares its minimal role, its scope and whether it needs a fresh second-factor code; a route without a declaration is refused. Routes that need scopes or a fresh code are refused until those checks exist.

## Logs

Text that comes from an instance goes through `safe_text.clean` before a log line: it is bounded in length, and CR, LF, other control characters and terminal escape sequences are neutralised.

## Audit log

Every action of the console that changes something is written to an audit log in the console database: today a change of the console settings (accepted or refused), a key rotation, an export and a verification of the log; each later feature adds its own actions (sign-in, instances, operators, scopes). An entry holds its rank, the UTC time, the operator (or `system`, or `cli` for a command on the host), the operator's role, the client address and browser, the action code, the result (`ok`, `failed` or `refused`), the instance and its name at that moment, and details.

The entry is written in the same database transaction as the action: if the entry cannot be written, the action fails and nothing changes.

What is never written:

- a field whose name says it holds a secret (`password`, `secret`, `token`, `api_key`, `private_key`, `totp`, `key`, `code`, `authorization` and their variants, at any depth of the details): the entry is refused, and the action with it;
- the password of a URL (`https://user:***@host`), or the value of a URL parameter with such a name;
- raw text typed by someone, such as an unknown account name: every text is cut to 256 characters, and control characters and terminal escapes are neutralised as in the logs.

No API route edits or deletes an entry, and the console never purges the log.

### Verifying the chain

Each entry carries the hash of the entry before it and its own hash: SHA-256 of the previous hash (64 hexadecimal characters, 64 zeros for the first entry), a line feed, and the canonical form of the entry. The canonical form is the JSON object of `at`, `actor`, `role`, `address`, `user_agent`, `action`, `result`, `instance_id`, `instance_name` and `details`, with sorted keys, no spaces (`,` and `:` as separators), non-ASCII characters written as UTF-8, and integers only (a decimal number in the details is stored as text). Ranks start at 1 and have no gap. The last rank and hash are kept apart as the head of the chain; writers take a lock on it in turn, so several console processes write one valid chain.

`POST /api/v1/audit/verify` walks the whole chain and answers with the first rank at fault and the reason (`missing`, `broken_link`, `altered`, `beyond_head`). The JSON export (`GET /api/v1/audit/export.json`) carries the entries, the starting hash and the head: the chain can be checked again from that file alone, away from the console. In the CSV export, a cell that a spreadsheet would run as a formula (starting with `=`, `+`, `-`, `@`, a tab or a line break) is prefixed with `'`. Both exports are themselves entries of the log.

### Limits

The chain proves that the log was not edited, cut or reordered in part. It does not stop someone who holds the database from rewriting the whole chain and its head: keep exports outside the console host and compare their head with a later export to detect that.
