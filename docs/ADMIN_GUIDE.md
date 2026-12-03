# Administration guide

## The first administrator

On the host of the console, with the same environment as the service (`CONSOLE_DATA_DIR`, `CONSOLE_DATABASE_URL`, the encryption key):

```
python -m ucm_console create-admin --username <name> [--display-name "<name shown>"] [--email <address>]
```

The command applies the pending migrations, creates a `console_admin` and prints a temporary password once, on its standard output only. At the first sign-in, that person chooses a password of their own, then sets up the second factor and receives ten backup codes. The audit journal records the creation with the actor `cli`.

The same command restores access when no administrator can sign in: it creates a new `console_admin`, never changes an existing account, and refuses a name that is taken.

## First sign-in

Every new account, and every account whose second factor was reset, goes through these steps before any page of the console opens; until the last one is confirmed, every address of the console comes back to them.

1. Sign in with the username and the temporary password.
2. **Choose your password** (12 to 1024 characters), when the password was set by an administrator.
3. **Set up your second factor**: scan the QR code with an authenticator app (any TOTP app), or type the key shown under it, then enter the 6-digit code the app shows.
4. **Backup codes**: ten codes, each of which opens the account once if the authenticator is lost. They are shown on this page only; download them or write them down, tick "I have saved my backup codes", then continue to the console.

The key and the backup codes are never kept by the browser: a reload of step 3 draws a new key, and the codes cannot be shown again (new ones can be generated from My account).

At each later sign-in, the console asks for the password, then for a code of the authenticator app or a backup code. An unknown username and a wrong password get the same message. A code is accepted once: the same code, or a backup code already used, is refused. After a backup code, the console tells how many are left.

## Roles

| Role | Can |
|---|---|
| `fleet_viewer` | read what the console shows, manage their own account |
| `fleet_operator` | as `fleet_viewer`, and act on instances (later versions) |
| `console_admin` | everything, including operators and console settings |

A `fleet_viewer` or `fleet_operator` sees only the instances of their scope; a `console_admin` sees them all, whatever scope is recorded for them.

## Giving a role and a scope

Set the role when you create the operator, or change it later. Then give the scope with `PUT /api/v1/operators/<id>/scope` (see [API.md](API.md#roles-and-scopes)), which asks for a fresh code. A scope is one of:

- **All instances** (`all`);
- **Instances carrying these labels** (`labels`): an instance is in scope when it carries at least one of them, including instances labelled later;
- **These instances** (`instances`), named by their ids.

An empty scope is refused. Until a scope is given, a new `fleet_viewer` or `fleet_operator` sees no instance. Changing a scope gives every open session of the operator a new id: their browser must sign in again, and the new scope applies at once. Every change is written to the audit log with the scope before and after.

## Operators

Administration is open to `console_admin` only. Every change below asks for a fresh code from the administrator's authenticator app (or one of their backup codes), except lifting a lock.

- **Create an operator**: username (lower case; letters, digits, `.`, `_`, `@`, `-`), display name, optional e-mail, role. The console draws a temporary password and shows it once; give it to the person by a channel you trust. They must replace it and set up their second factor before anything else is open to them.
- **Change the role, the name or the e-mail; disable or enable**. A change of role gives every open session of the operator a new id: their browser must sign in again. Disabling closes all their sessions.
- **Guards**: the last active `console_admin` can be neither disabled nor given another role (`last_admin`), and nobody can disable their own account (`cannot_disable_self`).
- **Reset the password**: a new temporary password, shown once; the operator's sessions are closed. Their second factor stays: they prove it first, then choose a new password.
- **Reset the second factor**: the authenticator secret and the backup codes are deleted and the sessions closed; at the next sign-in the operator sets up a new second factor.
- **Lift the lock** of an account name after too many failures. A lock on an address ends on its own.
- **Close the sessions** of an operator.

## Adding an instance

Adding, editing and removing instances is open to `console_admin` only, and each change asks for a fresh code (a code of the authenticator app or a backup code). Other roles see neither the "Add an instance" entry nor its page.

"Add an instance", on the Instances page, opens a wizard in three steps.

1. **Address and key.** On the instance, open My account, API keys, and create a key for this console: with the `read:instance` scope alone, or with the Instance management preset if this console will also start backups and updates later. Restrict it to the console's address (the wizard names it as your browser reaches the console) and give it an expiry. Use an account for this console only, so the instance's audit log names it. In the console, give a name (the host of the address when left empty), the HTTPS address of the instance (or of its load balancer for a cluster) and labels separated by commas. "Connect" opens a TLS connection without any key and reads the certificate the instance presents.
2. **Certificate.** Compare the fingerprint, shown in full, with the one the instance shows in Settings, HTTPS, Fingerprint (SHA256). Choose how the console trusts the instance: its public key pinned (offered first; a certificate renewed on the same key still passes), a CA you paste in PEM, or the system CAs (offered only when they trust the certificate). "Next" stays unavailable until you tick "I compared the fingerprint with the instance's and they match"; changing the address on the first step drops that confirmation.
3. **Checks.** Paste the key and a fresh code, then "Add the instance". The key field is a password field the browser is asked not to fill or keep; it is emptied whenever you leave this step and once the instance is added. The console sends the key only now, and only to the certificate you confirmed: it reads the key's scopes, networks and expiry, then the state of the instance, and stores the key encrypted. It is never shown again. The step then lists what was read (version, single node or cluster, instance ID, scopes) and each warning.

The key is refused when it lacks `read:instance` or holds any scope other than `read:instance`, `write:backups`, `write:updates` and `read:settings`, wildcards included (`*`, `admin:*`, `read:*`, `*:settings`…): the refusal names the scopes in excess, and "Add the instance" stays unavailable until another key is pasted. `read:settings` is accepted with a warning. Other warnings, which do not stop the enrolment: a key bound to no network, a key that never expires, a key that expires within 14 days, an instance of UCM 3.1 to 3.4 (its key reaches more than its scopes, see [SECURITY.md](SECURITY.md#the-key-of-an-instance)), and a cluster, whose key network binding only holds when its load balancer is declared to UCM as a trusted proxy.

An instance already in the console, by its address or by the `instance_id` it reports, is refused: the wizard goes back to the address. If the instance presents another certificate between your comparison and the add, nothing is sent with the key: the wizard goes back to the certificate step with the new fingerprint, to compare again.

### What the diagnostics mean

Each failure of the wizard, and of the boxes below, is told by one sentence.

| Diagnostic | Meaning |
|---|---|
| No answer since … | The connection closed before a complete answer, or the instance answered with a server error. |
| The instance did not answer within … s | No connection, TLS handshake or answer in time: check the address, the route and the firewall. |
| The console could not connect to … | The name does not resolve, the connection is refused, or the TLS handshake failed. |
| The certificate presented is not trusted | The CA you pasted, or the system CAs, do not trust the certificate: pin its key or provide its CA. |
| The instance presents a different key from the one confirmed | The pinned key changed: see [When the certificate changes](#when-the-certificate-changes). |
| The instance at this address now reports another instance ID | A reinstallation, or a database restored or copied: review the identity or remove the instance. |
| The API key was refused (401) | The key is revoked, expired or mistyped. |
| The key is not allowed from the console's address (403) | The key's allowed networks do not hold the console's address: add it on the instance. |
| The instance's administration access list refuses the console's address (403) | The instance's own access list refuses the console. |
| The instance is in safe mode | UCM runs in safe mode on the instance, with the reason it gives. |
| The instance answered with a redirect | The console follows no redirect: enter the final address. |
| This instance has no state route | UCM 3.1 or later is required. |
| The instance reports state schema … | This console does not read that schema: update the console. |
| The answer is larger than … | The answer went past the size limit and was refused. |
| The answer does not match the state contract | The instance answered something else than UCM's recorded answers. |
| This address is refused | Loopback, link-local and cloud metadata addresses are never contacted, whatever name leads to them. |
| This key carries more than the console needs | The scopes in excess are named: create a key with the Instance management preset only. |
| This key lacks … | The key has no `read:instance`. |
| The key could not be found among its owner's keys | Paste the key in full, as the instance showed it. |
| This instance is already in the console as … | Another entry has this address or this instance ID. |

## Editing an instance

"Edit" changes the name, the address and the labels; "Save" asks for a fresh code. Changing the address shows the certificate of the new address first, to compare and confirm as in the wizard, and **erases the stored key**: the console then asks for the key again ("Replace the key", `PUT /api/v1/instances/<id>/key`), and it goes only to the new address. The erased key stays valid on the instance until you revoke it there; the audit log keeps its prefix. Changing the trust mode alone (a pasted CA included) goes through the API (`PATCH /api/v1/instances/<id>`) with the same effect.

"Replace the key" pastes a new key, checked as in the wizard, through the trust already confirmed.

## When the certificate changes

With a pinned key, a certificate renewed on the same key passes unnoticed. A new key stops every authenticated request to the instance ("The instance presents a different key from the one confirmed"). "Review the certificate" shows the public key confirmed before and the one presented now, side by side, with the certificate presented (fingerprint, subject, issuer, validity). Compare the fingerprint with the one the instance shows, tick the box, give a fresh code, then "Trust the new key": the key of the console is kept, and requests go through again on the new key. Nothing is trusted without the box and the code. With a provided CA or the system CAs, any certificate they trust passes.

When the instance reports another `instance_id` (a reinstallation), "Review the identity" shows the known and the reported ID. Accept the new identity only if the reinstallation was on purpose; otherwise remove the instance and look for the cause. A key that belongs to another instance than the one known is refused.

## Removing an instance

"Remove" asks for the name of the instance, typed exactly as it is, and a fresh code; the button stays unavailable until both are given. The console asks the instance to revoke the console's key, then deletes its copy of the key and everything it kept about the instance (labels, and the state history of later versions); nothing on the instance is deleted. If the instance does not answer, the removal goes on and the answer says so with the prefix of the key: revoke that key on the instance yourself. The audit log keeps the removal and how the revocation went.

## Instance states

The collector polls each instance once a period and keeps what it last read; the inspector and every view read that, never the instance itself. "Poll now" (`fleet_operator` and up, in their scope) asks for a poll at the next step, at most once every 10 seconds per instance, and is written to the audit log.

| State | Meaning | What to do |
|---|---|---|
| `pending` | added, not read yet | wait for the first poll, or poll now |
| `up` | the instance answers and reports its health `ok` | nothing |
| `degraded` | it reports its health `degraded` (a failed check), or a node of the cluster is late | read the checks or the nodes on the instance |
| `maintenance` | it reports a maintenance (an HA restore, a migration) | wait for its end |
| `safe_mode` | it answers 503: UCM runs in safe mode | read the reason in `detail` and fix it on the instance |
| `down` | three polls in a row failed to connect or to get an answer | check that the instance runs and that the console reaches it |
| `auth_failed` | the key is refused (401), refused from the console's address (403), or the administration access list of the instance refuses that address (403) | check the key on the instance, its networks, or the access list |
| `tls_mismatch` | the instance presents another public key than the one confirmed, or a certificate its trust mode no longer accepts; polling stops, nothing authenticated is sent | compare the new fingerprint out of band, then confirm it ("Trust the new key"); polling resumes |
| `identity_changed` | it reports another `instance_id` than the one enrolled; polling stops | accept the new identity only after a reinstallation made on purpose, otherwise remove the instance |
| `unsupported` | no state route (UCM older than 3.1) or a state of an unknown shape | update the instance |

In `down`, `auth_failed`, `tls_mismatch` and `identity_changed`, the values shown are those of the last answer, with their age; they are never shown as fresh. An instance that reports no `instance_id` (its database does not answer) stays polled, with its identity shown as unconfirmed. Every change of state is kept, with its cause, for `collector.retention_days`.

Once an hour the collector also reads its key again: the scopes, networks and expiry shown are refreshed, a scope wider than the console allows is flagged (the key is kept: replace it with a narrower one), and on UCM 3.1 to 3.4 a key of the same account that the console does not hold is flagged.

## Labels

A label is `key:value` (`env:production`, `client:acme`, `site:paris`) or one word (`fips`, `partner`): lower case letters, digits, `.`, `_` and `-`, at most 64 characters. Scopes are built on labels. A label that a scope or an objective uses cannot be deleted; renaming a label renames it on the instances, in the scopes and in the objectives at once.

## Settings

| Setting | Default | Range | Meaning |
|---|---|---|---|
| `session.idle_minutes` | 30 | 5 to 1440 | a session without any API request for this long is closed |
| `sign_in.lockout_threshold` | 5 | 3 to 50 | failures that lock an account name |
| `sign_in.address_lockout_threshold` | 20 | 5 to 1000 | failures that lock a client address |
| `sign_in.lockout_minutes` | 15 | 1 to 1440 | window in which failures are counted, and length of the lock |
| `collector.period_seconds` | 60 | 10 to 3600 | how often each instance is polled (each interval drawn within 10 % of it) |
| `collector.retention_days` | 30 | 1 to 3650 | how long the history of state changes is kept |

They are changed with `PUT /api/v1/settings` (see [API.md](API.md)), which needs a fresh code.

The network access list (`access.allowed_networks`) is described in [SECURITY.md](SECURITY.md); if it locks every administrator out, `python -m ucm_console reset-access-list` on the console host puts `CONSOLE_ALLOWED_NETWORKS` back in force.

## Your account

**My account**, in the avatar menu, is open to every role. Each change there asks for a fresh code (a code of the authenticator app or a backup code) in a confirmation dialog; a wrong code leaves the dialog open and changes nothing.

- **Password**: the current password and the new one. Once changed, every other session of the account is closed.
- **Second factor**: the date it was set up and the number of backup codes left. "Generate new backup codes" shows ten new codes once; the old ones stop working.
- **Sessions**: the open sessions with their address, browser and last activity. "Close the other sessions" keeps only the one in use. The API also closes a single session (`DELETE /api/v1/account/sessions/<id>`).

**Sign out**, in the same menu, closes the session on the server; the browser's Back button then leads to the sign-in page, not to the page left.
