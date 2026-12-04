# Security

## What the console stores and how it is encrypted

The console keeps its own database (SQLite or PostgreSQL). Secrets in it, such as the API key the console holds for each instance, are sealed with Fernet (AES-128-CBC with HMAC-SHA256, both FIPS-approved primitives) under the console encryption key. Everything else in the database is stored in clear.

The key is never written to the database. It comes from one place:

- `CONSOLE_KEY_ENCRYPTION_KEY`, a Fernet key (32 bytes, URL-safe base64), or
- `master.key` in the data directory, when the variable is not set.

When the variable is set, `master.key` is not read, even if the variable holds a wrong key. Keep the key out of the backups of the database: the database alone gives no secret, the database and the key give them all.

At start, the console checks every sealed value of every registered column:

- no sealed value anywhere: it starts, with or without a key;
- sealed values and no key: it refuses to start;
- sealed values that the configured key does not open: it refuses to start.

The same check runs for every command: `serve`, `migrate`, `rotate-key`, `reset-access-list` and `create-admin`. Neither the key nor a database password appears in the start logs, nor in the error printed or raised when the database cannot be reached.

### Rotating the key

Stop the console first, every console that shares the database. `python -m ucm_console rotate-key` refuses to run while `serve` holds the data directory, and `serve` refuses to start during a rotation; a console on another host is not seen. The command draws a new key and reseals every value of every registered column in one database transaction. If anything fails, the transaction is rolled back and the old key still opens everything.

- Key in `master.key`: the new key is first written to `master.key.new` (mode 0600), the database is resealed, then `master.key` is replaced and the old key is gone. If the command stops between the two, the start is refused and the message names `master.key.new` when that file opens every value: move it onto `master.key`. The console never falls back to it by itself.
- Key in `CONSOLE_KEY_ENCRYPTION_KEY`: give `--new-key-file <path>`; the new key is written there (mode 0600) before the database changes. Set the variable to it before the next start.

The command never prints the key. Database archives taken before the rotation open only with the old key: keep it with them or destroy both.

## HTTPS

The console serves HTTPS itself. A certificate and key given by `CONSOLE_TLS_CERT` and `CONSOLE_TLS_KEY`, or placed in the data directory as `https_cert.pem` and `https_key.pem`, are used as they are. Otherwise a self-signed certificate (P-256) is created at the first start, its key in mode 0600, and kept for every later start; an existing file is never overwritten. The private key never appears in a log.

## HTTP protections

Every response carries `Content-Security-Policy` (no inline script or style, `frame-ancestors 'none'`), `Referrer-Policy: no-referrer`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff` and `X-Frame-Options: DENY`; API responses add `Cache-Control: no-store`.

## Network access list

The setting `access.allowed_networks` limits which client addresses reach the console; `/health` stays reachable from anywhere for health probes. An empty list lets every address in. Its default is `CONSOLE_ALLOWED_NETWORKS`. Changing it through the API needs `console_admin` and a fresh second-factor code, and a list that would exclude the caller's own address is refused.

If the stored list still shuts every administrator out (an address that changed, a proxy added later), run `python -m ucm_console reset-access-list` on the console host, with the same configuration as `serve`. It forgets the stored list, so `CONSOLE_ALLOWED_NETWORKS` applies again, prints the list now in force, and writes a `settings_changed` entry to the audit log.

Behind a reverse proxy, declare it in `CONSOLE_TRUSTED_PROXIES`: the console then reads `X-Forwarded-For` from the right and stops at the first address that is not a declared proxy. The header is ignored when the connection does not come from a declared proxy, and a malformed entry makes the address unknown, which the access list refuses.

## How the console reaches an instance

All traffic to an instance goes through one client (`instance_client`), over HTTPS only. The API key is sent in the `Authorization: Bearer` header, never in the URL, and never appears in an error message, a log line or a trace: when an instance or a proxy echoes the header back (in an error message or a redirect location), the key is replaced by `[api key]` before the text is kept or cut.

### Trust modes

Each instance is trusted in one of three ways:

- **System CAs**: the certificate must chain to a CA of the operating system's trust store and match the name of the address.
- **Provided CA**: the certificate must chain to the CA certificate (PEM) given for the instance, and only to it, and match the name of the address.
- **Pinned key**: the certificate may be anything, as long as its public key has the SHA-256 (of the SubjectPublicKeyInfo) confirmed when the instance was added. A renewed certificate that keeps the key is accepted; another key is refused.

The check is made right after the TLS handshake and before the request is written: a peer that fails it receives no byte of request, so never the key. Reading the certificate of a new instance (`probe`) sends no request at all; it reports the SHA-256 of the certificate and of its public key, the subject, the issuer, the validity and whether the system CAs accept it. Every call also returns the end of validity of the certificate the instance presented.

### What is never followed

- A redirect is an error (`redirect`), reported with its location and never followed.
- The proxy variables of the environment (`HTTPS_PROXY`, `ALL_PROXY` and the others), `.netrc`, `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE` are not read.
- No URL received from an instance is followed or stored.
- Answers are bounded: connection, read and total time limits (a slow trickle still ends at the total limit), 1 MiB per answer, JSON only, nesting and list sizes bounded. Each answer is checked against the shape UCM records for it: a field more passes, a missing field or a field of another type is an error (`schema`).

### Addresses refused

The name of an instance is resolved once per call, the addresses it gives are checked, and the connection goes to one of those addresses: the name is never resolved a second time. If any address is refused, the instance is refused (`forbiddenAddress`):

- loopback, link-local, unspecified and multicast addresses;
- cloud metadata endpoints (AWS with its EKS Pod Identity Agent, Azure, GCP, DigitalOcean, Alibaba, Oracle, Scaleway, in IPv4 and IPv6);
- the same addresses written in an IPv6 form that carries an IPv4 address (mapped, compatible, 6to4, Teredo, NAT64, ISATAP);
- the console's own addresses (the address of `CONSOLE_BIND`, and any address this host can bind; on a host that binds any address, `ip_nonlocal_bind`, the addresses of its interfaces).

Private networks are allowed: instances live there. No setting, environment variable or command-line option opens loopback; the tests reach their local fake instances through a resolver and a connector that only the test code installs, and the address check still runs on what that resolver returns.

### Two generations of UCM

`GET /api/v2/auth/verify` tells the console which generation an instance belongs to, whatever version number it announces. With an `api_key` block (UCM of the 3.5 series and later), the console reads its key there and then its own key row. Without it (UCM 3.1 to 3.4), it reads the scopes from `verify` and finds its key in the list of the account's keys by its prefix; a 403 on that list is an answer, not a failure. The console never lists or creates keys on a recent instance, never reads the owner's account, and never calls a database or settings route.

## The key of an instance

The console holds one UCM API key per instance, sealed under the console key like every secret (column `instances.api_key_sealed`, covered by `rotate-key`). No route answers with it, no export holds it, and the audit log keeps its prefix only (the first 12 characters, as UCM shows them).

**What the key can.** The console reads the state of the instance (`read:instance`). `write:backups` and `write:updates` are admitted for a later version and not used by this one. Any other scope is refused at enrolment, wildcards included, because a key copied out of the console would carry it: `admin:settings` and `write:settings` reach the database and SMTP settings of the instance (on UCM 3.1 to 3.4, a database switch copies the whole base to an address of the caller's choice), `read:apikeys` and `write:apikeys` list and revoke the account's other keys, `*` and `admin:*` reach everything. `read:settings` is accepted with a warning: UCM's Instance management preset still carries it, and it exposes webhook addresses and notification recipients.

**Where the key goes.** It leaves the console only after the operator confirmed the certificate the console sees at that moment, and only to an instance that passes the trust mode chosen then. Changing the address or the trust mode erases it, so that a console administrator cannot redirect an existing key to a server of their own; a new key must be pasted.

**UCM 3.1 to 3.4.** On these versions a key reaches more than its scopes (it can list and revoke the account's other keys), and nothing in the key says so. The console accepts such an instance with a warning; update the instance to 3.5 or later.

**Current version.** The current version of the fleet, against which each instance's versions behind are counted, comes from what the instances announce (`update.latest_version`) or run; an instance could announce any value, so the console keeps only values of UCM's version form, names their source, and triggers nothing from it.

**Removal.** The console asks the instance to revoke its own key before erasing its copy. An instance that does not answer keeps the key valid: the console says so, with the prefix to revoke by hand.

## Access policy

Every route declares its minimal role, its scope and whether it needs a fresh second-factor code; a route without a declaration is refused. A test walks every route of the application and fails on a route without a declaration, on a route about one instance that does not name it, or on a non-public route that names an instance without checking it against the caller's scope.

## Roles and scopes

Three fixed roles, one per operator: `fleet_viewer` reads; `fleet_operator` can do everything a `fleet_viewer` can, and will act on instances; `console_admin` sees every instance and administers the console. `GET /api/v1/roles` gives the roles and what each may do.

A `fleet_viewer` or `fleet_operator` sees only the instances of their scope: the whole fleet, the instances carrying at least one of a set of labels, or a list of instances. The scope is read from the database at every request, so a label added to an instance, or a changed scope, takes effect at the next request. An operator with no scope recorded sees no instance; an empty scope cannot be saved.

- **Nothing outside the scope.** A list or a count of instances is computed on the caller's scope by the server: no route answers with the name, address or identifier of an instance outside it, nor with a total that counts it.
- **Outside and unknown answer alike.** A request about an instance outside the scope gets the same 404 `not_found`, with the same body, as a request about an instance that does not exist. Both are written to the audit log as `out_of_scope`, with whether the instance exists. Every such request is written, without a rate limit: a request about an unknown instance does the same work as one about an existing instance outside the scope, so the time of the answer does not tell them apart. A signed-in operator who probes identifiers therefore adds one audit entry per request; the entries name the operator, and an administrator can disable the account.
- **Who changes a scope.** Only a `console_admin`, with a fresh second-factor code. The audit log keeps the scope before and after. The operator's open sessions get new ids, so their browser must sign in again.
- **Renaming or deleting a label** also needs a fresh code, since labels make scopes. A scope may name a label that does not exist yet: a rename onto that name widens it, and the audit entry `label_renamed` names each operator whose scope widens.
- **Who acknowledged an alert.** The name of the operator who acknowledged an alert is shown to every role that reads the alerts of that instance, `fleet_viewer` included; the audit log, with the rest of what that operator did, stays reserved to `console_admin`.

## Who can sign in

Named operators, each with a password and a second factor. The second factor (TOTP, RFC 6238) is mandatory on every account, with no exception and no setting to turn it off.

- **First access.** An account created by an administrator, or whose second factor was reset, reaches only the enrollment routes after its password is accepted: every other route answers 401. It first replaces its temporary password, then confirms a code from its authenticator app. An account whose password was reset but which keeps its second factor proves that factor before it may choose a new password.
- **Passwords** are hashed with PBKDF2-HMAC-SHA256, 600,000 iterations and a 128-bit salt, and have at least 12 characters.
- **TOTP secrets** are sealed under the console key like any other secret, and `rotate-key` reseals them. A code is accepted once: after it, neither the same code nor an earlier one of its window opens a session or confirms an action.
- **Backup codes**: ten codes of 80 random bits, shown once when the second factor is set up or when the operator asks for new ones (which needs a fresh code and replaces the old ones). The database keeps only their SHA-256; each one works once.
- **Sessions** live in the database, which keeps only the SHA-256 of the session id. The cookie `__Host-ucm_console_session` is `Secure`, `HttpOnly`, `SameSite=Strict`, for the path `/` and without an expiry date. The session id changes when the password is accepted, again when the second factor is, and when the operator's role changes: a cookie of the old id opens nothing. Signing out closes the session on the server; so does inactivity longer than the setting `session.idle_minutes` (default 30). Changing one's password closes one's other sessions.
- **CSRF.** Every `POST`, `PUT`, `PATCH` or `DELETE` under `/api/` made with a session carries the header `X-CSRF-Token`, derived from the session id; the console sends it in the same header with every new session id, and `GET /api/v1/auth/session` returns it. A write without it is refused before anything runs.
- **Lockout.** Failed passwords, second-factor codes and step-up codes are counted per account name and per client address. After `sign_in.lockout_threshold` failures for one name (default 5), or `sign_in.address_lockout_threshold` from one address (default 20), within `sign_in.lockout_minutes` (default 15), sign-in is refused with `locked`, even with the right password, until the window has passed. An unknown name is counted and locked like a known one, and a wrong password gets the same answer as an unknown name. A `console_admin` can lift the lock of an account name.
- **Rate limit.** Each address may make 30 sign-in or second-factor attempts per minute, failed or not; beyond that it gets `rate_limited` with `Retry-After`.
- **Step-up.** An action that needs a fresh code reads it from the header `X-Fresh-Code`: a TOTP code or a backup code, spent by the check. A missing or wrong code refuses the action before it runs, so nothing changes.

The client address used for the lockout and the rate limit is the one the access list sees (see above, with `CONSOLE_TRUSTED_PROXIES`); an IPv6 client is counted by its /64 prefix, since one host can hold the whole prefix. Parallel attempts are counted one after the other: the threshold holds however many arrive together. No password, code, TOTP secret or session id is written to a log or to the audit journal; the temporary password and the backup codes appear only in the one response that creates them.

## Logs

Text that comes from an instance goes through `safe_text.clean` before a log line: it is bounded in length, and CR, LF, other control characters and terminal escape sequences are neutralised.

## Audit log

Every action of the console that changes something is written to an audit log in the console database: sign-in and its failures, changes of passwords, second factors and sessions, operators, the console settings (accepted or refused), a key rotation, an export and a verification of the log; the action codes are listed in [API.md](API.md#audit-actions). An entry holds its rank, the UTC time, the operator (or `system`, or `cli` for a command on the host), the operator's role, the client address and browser, the action code, the result (`ok`, `failed` or `refused`), the instance and its name at that moment, and details.

The entry is written in the same database transaction as the action: if the entry cannot be written, the action fails and nothing changes.

What is never written:

- a field whose name says it holds a secret (`password`, `secret`, `token`, `api_key`, `private_key`, `totp`, `key`, `code`, `authorization` and their variants, at any depth of the details): the entry is refused, and the action with it;
- the password of a URL (`https://user:***@host`), or the value of a URL parameter with such a name;
- raw text typed by someone, such as an unknown account name: every text is cut to 256 characters, and control characters and terminal escapes are neutralised as in the logs.

No API route edits or deletes an entry, and the console never purges the log.

### Verifying the chain

Each entry carries the hash of the entry before it and its own hash: SHA-256 of the previous hash (64 hexadecimal characters, 64 zeros for the first entry), a line feed, and the canonical form of the entry. The canonical form is the JSON object of `at`, `actor`, `role`, `address`, `user_agent`, `action`, `result`, `instance_id`, `instance_name` and `details`, with sorted keys, no spaces (`,` and `:` as separators), non-ASCII characters written as UTF-8, and integers only (a decimal number in the details is stored as text). Ranks start at 1 and have no gap. The last rank and hash are kept apart as the head of the chain; writers take a lock on it in turn, so several console processes write one valid chain.

`POST /api/v1/audit/verify` walks the whole chain and answers with the first rank at fault and the reason (`missing`, `broken_link`, `altered`, `beyond_head`). The JSON export (`GET /api/v1/audit/export.json`) carries the entries, the starting hash and the head: the chain can be checked again from that file alone, away from the console. In the CSV export, a cell that a spreadsheet would run as a formula (starting with `=`, `+`, `-`, `@`, a tab or a line break) is prefixed with `'`. Both exports are themselves entries of the log.

## Reports

A report leaves the console as a file, so it is bounded where the screens are: whoever produces one gets the instances of their own scope, or of one label of it, never more, and a label outside the scope is refused like a label that does not exist. Any role may produce the four reports on instances; `console_activity`, which counts what operators did, is for `console_admin` only. A report holds what the console computed (verdicts, counts, dates, names and addresses of the instances in scope), never a log line, a key or an answer of an instance. Each file produced is written to the audit log with its nature, scope, period and format; the preview is not. In the PDF every string is drawn as text with the embedded fonts: no markup, no link, no image, no network access and no file named by data is ever handed to the PDF library. In the CSV, a cell a spreadsheet would run as a formula is prefixed with `'`, as in the audit export. See [REPORTS.md](REPORTS.md).

## What the console keeps over time

Besides the state of each instance and its 30 days of transitions (`collector.retention_days`), the console keeps one row per instance and UTC day in `daily_aggregates`, for 13 months (396 days): the number of polls and answers, the version running at the last poll and whether it was current, the age in hours of the oldest newest-backup seen that day and whether it met the objective applied (and that objective), the worst verdict of each dimension, and the seconds of the day found available, unavailable or not read (migration 010). It holds numbers, booleans, a version number and verdicts only: no CA name, health message or raw answer. A day the console did not poll has no row. The collector that holds the lease purges older rows every hour, and the rows go with their instance when it is removed. The rows still say when an instance was up to date; keep the volume of the database encrypted.

### Limits

The chain proves that the log was not edited, cut or reordered in part. It does not stop someone who holds the database from rewriting the whole chain and its head: keep exports outside the console host and compare their head with a later export to detect that.
