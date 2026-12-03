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

## Roles and scopes

Administration, Roles and scopes shows the three fixed roles and what each may do, as the console's own access table gives it:

| Role | Can |
|---|---|
| `fleet_viewer` | read what the console shows, manage their own account |
| `fleet_operator` | as `fleet_viewer`, and act on instances (later versions) |
| `console_admin` | everything, including operators, labels, console settings and the audit log |

A `fleet_viewer` or `fleet_operator` sees only the instances of their scope; a `console_admin` sees them all, whatever scope is recorded for them. A scope is one of:

- **All instances** (`all`);
- **Instances with these labels** (`labels`): an instance is in scope when it carries at least one of them, including instances labelled later;
- **These instances** (`instances`), chosen in a list.

An empty scope is refused, and the page says so before anything is sent. The scope is chosen when the operator is created, and changed later in the operator's panel (or with `PUT /api/v1/operators/<id>/scope`, see [API.md](API.md#roles-and-scopes)); both ask for a fresh code. An operator created without a scope (by the API) sees no instance until one is given. Changing a scope gives every open session of the operator a new id: their browser must sign in again, and the new scope applies at once. Every change is written to the audit log with the scope before and after.

## Operators

Administration is open to `console_admin` only: for any other role its pages and the Audit log answer as a page that does not exist, and the rail does not list them. Every change below asks for a fresh code from the administrator's authenticator app (or one of their backup codes) in the dialog of the change, except lifting a lock.

The Operators section lists every account with its role, scope, second factor (set up or pending), state (active, locked or disabled) and last sign-in, with a search on name, username and e-mail and a filter by role. Selecting a name opens the operator's panel.

- **Create an operator**: username (lower case; letters, digits, `.`, `_`, `@`, `-`), display name, optional e-mail, role, and the scope of a fleet role. The console draws a temporary password and shows it once, in a dialog that forgets it when closed; give it to the person by a channel you trust. They must replace it and set up their second factor before anything else is open to them.
- **Change the role, the scope, the name or the e-mail; disable or enable**. A change of role gives every open session of the operator a new id: their browser must sign in again. Disabling closes all their sessions.
- **Guards**, shown in the panel before anything is sent: the last active `console_admin` can be neither disabled nor given another role (`last_admin`), and nobody can disable their own account (`cannot_disable_self`).
- **Reset the password**: a new temporary password, shown once; the operator's sessions are closed. Their second factor stays: they prove it first, then choose a new password.
- **Reset the second factor**: the authenticator secret and the backup codes are deleted and the sessions closed; at the next sign-in the operator sets up a new second factor.
- **Unlock** an account name locked after too many failures. A lock on an address ends on its own.
- **Close all sessions** of an operator: their browser goes back to the sign-in page.

## Adding an instance

Adding, editing and removing instances is open to `console_admin` only, and each change asks for a fresh code.

1. **On the instance**, open My account, API keys, and create a key for this console: with the `read:instance` scope alone, or with the Instance management preset if this console will also start backups and updates later. Restrict it to the console's address and give it an expiry. Use an account for this console only, so the instance's audit log names it.
2. **In the console**, give a name, the HTTPS address of the instance (or of its load balancer for a cluster), the key and the labels. The console first connects without the key and shows the certificate the instance presents.
3. **Compare the fingerprint** out of band: the instance shows the SHA-256 of its certificate in Settings, HTTPS, Fingerprint (SHA256). Confirm only if they match, and choose how the console trusts the instance: its public key pinned (a certificate renewed on the same key still passes), a CA you paste in PEM, or the system CAs (offered only when they trust the certificate).
4. **The console sends the key** only now, and only to the certificate you confirmed: it reads the key's scopes, networks and expiry, then the state of the instance, and stores the key encrypted. It is never shown again.

The key is refused when it lacks `read:instance` or holds any scope other than `read:instance`, `write:backups`, `write:updates` and `read:settings`, wildcards included (`*`, `admin:*`, `read:*`, `*:settings`…): the refusal names the scopes in excess. `read:settings` is accepted with a warning. Other warnings, which do not stop the enrolment: a key bound to no network, a key that never expires, a key that expires within 14 days, an instance of UCM 3.1 to 3.4 (its key reaches more than its scopes, see [SECURITY.md](SECURITY.md#the-key-of-an-instance)), and a cluster, whose key network binding only holds when its load balancer is declared to UCM as a trusted proxy.

An instance already in the console, by its address or by the `instance_id` it reports, is refused.

## Editing an instance

The name and the labels change at once. Changing the address or the trust mode (a pasted CA included) asks to confirm the certificate again and **erases the stored key**: paste the key again (`PUT /api/v1/instances/<id>/key`), and it goes only to the new address. The erased key stays valid on the instance until you revoke it there; the audit log keeps its prefix.

When the instance presents a new certificate on the same address, confirm it with "Trust the new key": the key is kept. When it reports another `instance_id` (a reinstallation), accept the new identity only if the reinstallation was on purpose; otherwise remove the instance. A key that belongs to another instance than the one known is refused.

## Removing an instance

Type the name of the instance and a fresh code. The console asks the instance to revoke the console's key, then deletes its copy of the key and everything it kept about the instance (labels, and the state history of later versions); nothing on the instance is deleted. If the instance does not answer, the removal goes on and the answer says so with the prefix of the key: revoke that key on the instance yourself. The audit log keeps the removal and how the revocation went.

## Labels

A label is `key:value` (`env:production`, `client:acme`, `site:paris`) or one word (`fips`, `partner`): lower case letters, digits, `.`, `_` and `-`, at most 64 characters. Scopes are built on labels.

Administration, Labels lists each label with the number of instances that carry it and the number of operators whose scope names it. **Rename** renames it on the instances, in the scopes and in the objectives at once. **Delete** removes it from the instances that carry it; a label that a scope or an objective uses cannot be deleted, and the page says how many operators it scopes instead of sending the deletion. Both ask for a fresh code.

## Console settings

Administration, Console settings groups what the console's own settings change; **Save** sends only the changed values and asks for a fresh code, **Discard the changes** puts the stored values back.

| Setting | Shown as | Default | Range | Meaning |
|---|---|---|---|---|
| `access.allowed_networks` | Allowed networks | `CONSOLE_ALLOWED_NETWORKS` | 0 to 256 networks | addresses or CIDR ranges that may reach the console, one per line; empty: every address |
| `session.idle_minutes` | Sign out after inactivity | 30 | 5 to 1440 | a session without any API request for this long is closed |
| `sign_in.lockout_threshold` | Failed attempts before a delay | 5 | 3 to 50 | failures that lock an account name |
| `sign_in.address_lockout_threshold` | (API only) | 20 | 5 to 1000 | failures that lock a client address |
| `sign_in.lockout_minutes` | (API only) | 15 | 1 to 1440 | window in which failures are counted, and length of the lock |

The page refuses, before sending, an access list that would leave out the address the console sees for your own session, and the server refuses it as well (`would_lock_out`). About shows the version of the console and where its encryption key was read (the key file or the environment, both outside the database), never the key. The same settings are changed with `PUT /api/v1/settings` (see [API.md](API.md)).

The network access list is described in [SECURITY.md](SECURITY.md); if it locks every administrator out, `python -m ucm_console reset-access-list` on the console host puts `CONSOLE_ALLOWED_NETWORKS` back in force.

## Audit log

The Audit log, open to `console_admin` only, lists what was done through the console, newest first: when, by which operator, the action, its target (an instance, a label or an operator), the outcome (succeeded, failed or refused) and the client address. A search covers operator, action, address, browser, instance and details; filters choose one action or one outcome. Selecting an action opens the whole entry as text: its browser, details, chain hash and the hash of the entry before it.

**Verify the chain** checks every entry from the first one: the page says how many entries were verified, or names the first entry at fault, which opens in one click. **Export the log** downloads the whole journal as CSV (cells that a spreadsheet would run as a formula are neutralised); **JSON** downloads it in a form that can be verified away from the console. Verifications and exports are entries of the log themselves. Nothing in the console edits or deletes an entry.

## Your account

**My account**, in the avatar menu, is open to every role. Each change there asks for a fresh code (a code of the authenticator app or a backup code) in a confirmation dialog; a wrong code leaves the dialog open and changes nothing.

- **Password**: the current password and the new one. Once changed, every other session of the account is closed.
- **Second factor**: the date it was set up and the number of backup codes left. "Generate new backup codes" shows ten new codes once; the old ones stop working.
- **Sessions**: the open sessions with their address, browser and last activity. "Close the other sessions" keeps only the one in use. The API also closes a single session (`DELETE /api/v1/account/sessions/<id>`).

**Sign out**, in the same menu, closes the session on the server; the browser's Back button then leads to the sign-in page, not to the page left.
